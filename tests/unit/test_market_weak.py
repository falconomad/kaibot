"""What a Custom rule does in a weak market (addenda/market_weak.md): when it is weak, the three actions, the slow
way back. One test for the decision, the carry-over and "sell everything"; the defaults are the registered filter."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from test_live_daily import I0, I1, POL, Harness, reference, venue_fills, venue_orders
from test_live_daily import data as _data
from test_profile_rules import one

from kaibot.engine import daily
from kaibot.engine import live_daily as ld
from kaibot.engine.daily import DailyView, carry_targets, decide_after_close, momentum_limits, price_exits
from kaibot.strategies import momentum as mom
from kaibot.strategies.user_rule import UserRule

data = _data
TREND = mom.VERSIONS["trend_momentum"]


def spy_view(c):
    c = np.asarray(c, dtype=float)[:, None]
    return DailyView(SimpleNamespace(sig_c=c, symbols=["SPY"], spy=0, col=None), len(c) - 1)


UP = np.linspace(100, 200, 300)


def tail(*last):
    return spy_view([*UP[:300 - len(last)], *last])


def test_the_defaults_are_the_registered_filter(data):
    for k in range(200, len(data.dates)):
        v = data.view(k)
        on = mom.market_on(v.close(200)[:, v.spy])
        assert TREND.market_weak(v) == (not on)
        assert not replace(TREND, market_filter=False).market_weak(v)
        assert mom.market_weak(UserRule("user_rule_1", ("calm",), 5, 5, "weekly", 2, True, "sp500", (), "x"), v) != on
    assert mom.market_weak(object(), data.view(300)) is False


def test_the_average_the_fall_and_the_wait():
    s = replace(TREND, market_days=100)
    dip = 175.0  # between SPY's 100-day average (about 183) and its 200-day one (about 166)
    assert s.market_weak(tail(dip)) and not TREND.market_weak(tail(dip))
    three = replace(s, market_wait=3)
    assert [three.market_weak(tail(*[dip] * n)) for n in (1, 2, 3, 4)] == [False, False, True, True]
    assert not three.market_weak(tail(dip, dip, dip, 199.0))  # one good close ends it
    fall = replace(TREND, market_filter=False, market_fall=0.10)
    top = float(UP[298])
    assert fall.market_weak(tail(top * 0.8999)) and not fall.market_weak(tail(top * 0.9001))
    assert not replace(TREND, market_fall=0.10).market_weak(tail(top * 0.95))
    assert fall.market_weak(tail(np.nan)) and TREND.market_weak(tail(np.nan))  # unknown is weak
    assert fall.market_weak(spy_view(UP[:100]))


def test_the_three_steps_back():
    s = replace(TREND, market_filter=False, market_fall=0.10, market_steps=True)
    got = [s.market_step(tail(150.0, *[199.0] * n)) for n in range(1, 13)]
    assert got == [1] * 5 + [2] * 5 + [3] * 2
    assert s.market_step(spy_view(UP)) == 3


def decide(s, data, k, held=()):
    return decide_after_close(s, data, k, data.day(k + 1), {h: 10.0 for h in held})


def _k(data):
    return next(k for k in range(I0, I1) if TREND.decision_day(data.day(k), data.day(k + 1)))


@pytest.fixture
def weak(monkeypatch):
    state = {"weak": True, "step": 3}
    monkeypatch.setattr(mom._Momentum, "market_weak", lambda self, v: state["weak"])
    monkeypatch.setattr(mom._Momentum, "market_step", lambda self, v: state["step"])
    return state


def test_hold_half_sizes_every_holding_at_half_and_back(data, weak):
    k = _k(data)
    weak["weak"] = False
    best = decide(TREND, data, k).features["buy"]
    held, new = best[:2], best[2:]
    s = replace(TREND, market_action="hold_half", market_steps=True)
    weak["weak"] = True
    tl = decide(s, data, k, held)
    assert tl.weights == {h: 0.5 for h in held} and tl.resize and tl.features["market_weak"]
    assert decide(TREND, data, k, held).weights == {h: 1.0 for h in held}
    weak["weak"] = False
    for step, size in ((1, 2 / 3), (2, 5 / 6), (3, 1.0)):
        weak["step"] = step
        w = decide(s, data, k, held).weights
        assert [w[h] for h in held] == pytest.approx([size] * 2) and all(w[n] == 1.0 for n in new if n in w)


def test_the_free_places_fill_in_three_steps(data, weak):
    k = _k(data)
    weak["weak"] = False
    s = replace(TREND, market_steps=True, max_names=8, enter_top=1.0, exit_top=1.0)
    every = decide(replace(s, market_steps=False), data, k).features["buy"]
    held = every[:2]
    for step, want in ((1, 2), (2, 3), (3, len(every) - 2)):  # six free places: a third, half, no cap here
        weak["step"] = step
        assert decide(s, data, k, held).features["buy"] == every[2:2 + want]


def test_sell_everything_is_checked_every_evening_and_only_then(data, weak):
    s = replace(TREND, market_action="sell_all")
    held = [data.symbols[int(j)] for j in np.flatnonzero(np.isfinite(data.raw_c[I0]))[:3]]
    lots = {h: (1.0, None) for h in held}
    assert price_exits(s, data, I0, lots) == {h: "weak_market" for h in held}
    assert price_exits(TREND, data, I0, lots) == {} and price_exits(s, data, I0, {}) == {}
    assert price_exits(replace(s, take_profit=0.1), data, I0, lots) == {h: "take_profit" for h in held}
    weak["weak"] = False
    assert price_exits(s, data, I0, lots) == {}


def test_an_unfinished_buy_waits_too(data):
    k = I0 + 20
    sym = decide(replace(TREND, market_filter=False), data, _k(data)).features["buy"][0]
    v = data.view(k)
    deep = replace(TREND, market_filter=False, market_fall=1e-9)
    if not deep.market_weak(v):  # SPY at its high that day: any later close below it
        k = next(k for k in range(k, I1) if deep.market_weak(data.view(k)))
    out, note = carry_targets(deep, "x", [(sym, 5, "buy")], {}, data, k - 1, k, {})
    assert out == [] and note["risk_off"]
    assert carry_targets(replace(TREND, market_filter=False), "x", [(sym, 5, "buy")], {}, data, k - 1, k,
                         {})[1]["risk_off"] is False
    assert daily.market_weak is mom.market_weak


@pytest.mark.parametrize("action", ["sell_all", "hold_half"])
def test_the_live_path_and_the_replay_agree(data, tmp_path, action):
    s = replace(TREND, market_fall=0.03, market_wait=2, market_action=action, market_steps=True, market_days=100)
    b = ld.live_builder(s, momentum_limits(s, POL, 100.0))
    states = [s.market_weak(data.view(k)) for k in range(I0 - 1, I1)]
    assert any(states) and not all(states)
    ref = reference(data, s, b)
    h = Harness(data, s, b, tmp_path)
    h.run()
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)
    assert venue_fills(ref.broker) != venue_fills(reference(data, TREND, b).broker)
    if action == "sell_all":
        said = [w for *_, x in h.journal.entries(kinds=("md_decision",)) for w in (x.get("exits") or {}).values()]
        assert "weak_market" in said


def test_the_profiles_settings_reach_every_rule():
    for rule in ("trend_momentum", "mom_12_1_band"):
        s = one({"rule": rule, "market_avg_days": "150", "market_fall_pct": 12, "market_wait_days": 3,
                 "market_action": "hold_half", "market_come_back": True}).strategy
        assert (s.market_days, s.market_fall, s.market_wait, s.market_action, s.market_steps) == \
            (150, 0.12, 3, "hold_half", True)


@pytest.mark.parametrize("bad", [{"market_avg_days": 200}, {"market_avg_days": "50"}, {"market_fall_pct": 2},
                                 {"market_wait_days": 0}, {"market_wait_days": 1.5}, {"market_action": "short"},
                                 {"market_come_back": 1}])
def test_a_bad_value_is_refused(bad):
    with pytest.raises(ValueError):
        one(bad)


def test_a_decision_in_a_weak_market_says_so(data, weak):
    """R50-WEB-1: `buy` is empty then, and `features.risk_off` is the reason; reporting only."""
    k = _k(data)
    got = decide(TREND, data, k)
    assert got.features["risk_off"] is True and got.features["buy"] == []
    weak["weak"] = False
    got = decide(TREND, data, k)
    assert "risk_off" not in got.features and got.features["buy"]
