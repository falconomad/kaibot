"""The single builder's further signals, weights, scores and checks (addenda/own_rule.md, Amendment 1), and the
decision days and new-stock cap every Custom rule gets. Point-in-time, refused when unknown, off by default."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from test_own_rule import _day, own
from test_own_rule import fx as _fx
from test_profile_rules import POL, _decide, one

from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import DailyView, run_daily
from kaibot.strategies import momentum as mom
from kaibot.strategies import own_signals as sig
from kaibot.strategies.own_rule import OwnRule
from kaibot.strategies.user_rule import SIGNALS, _pct_rank, raw_signal, signal_score

fx = _fx


def view(c, raw=None, vol=None, adv=None):
    """A view over closes `c` (rows x columns); column 0 is SPY."""
    c = np.asarray(c, dtype=float)
    d = SimpleNamespace(sig_c=c, raw_c=c if raw is None else raw, symbols=[f"S{j}" for j in range(c.shape[1])], spy=0,
                        raw_v=np.ones_like(c) if vol is None else vol, adv=np.full_like(c, 1e9) if adv is None else adv,
                        col=None)
    return DailyView(d, len(c) - 1)


def walk(n=260, m=6, seed=3):
    r = np.random.default_rng(seed).normal(0.0004, 0.01, (n, m))
    return 100 * np.exp(np.cumsum(r, axis=0))


OK = np.ones(6, dtype=bool)


# ------------------------------------------------------------------ the signals


def test_beats_market_is_the_return_the_tie_to_the_market_does_not_explain():
    spy = walk(m=1)[:, 0]
    r = np.diff(np.log(spy))
    twice = np.r_[100, 100 * np.cumprod(1 + 2 * (np.exp(r) - 1))]
    extra = np.r_[100, 100 * np.cumprod(1 + 2 * (np.exp(r) - 1) + 0.001)]
    x = sig.value("beats_market", view(np.column_stack([spy, twice, extra])), np.ones(3, dtype=bool))
    assert x[2] > x[1] + 0.08 and abs(x[0]) < 1e-9
    y = sig.value("low_beta", view(np.column_stack([spy, twice, np.full(260, 50.0)])), np.ones(3, dtype=bool))
    assert y[1] == pytest.approx(-2, abs=1e-6) and y[2] == pytest.approx(0, abs=1e-12) and np.argmax(y) == 2


def test_dip_in_trend_wants_a_fall_and_an_uptrend():
    up = np.linspace(100, 200, 260)
    dip, small, down = up.copy(), up.copy(), np.linspace(200, 100, 260)
    dip[-5:] *= 0.93
    small[-5:] *= 0.98
    x = sig.value("dip_in_trend", view(np.column_stack([up, dip, small, down])), np.ones(4, dtype=bool))
    assert x[1] > x[2] > x[0] and np.isnan(x[3])


def test_busy_compares_the_last_week_with_the_quarter_before_and_a_split_is_not_trading():
    c = np.full((260, 3), 100.0)
    vol = np.full_like(c, 1000.0)
    vol[-5:, 1] = 3000.0
    raw = c.copy()
    raw[-5:, 2], vol[-5:, 2] = 50.0, 2000.0  # a two-for-one split: twice the shares at half the price
    x = sig.value("busy", view(c, raw=raw, vol=vol), np.ones(3, dtype=bool))
    assert x == pytest.approx([1.0, 3.0, 1.0])


@pytest.mark.parametrize("key", sig.ALL_SIGNALS)
def test_every_signal_reads_only_the_past_and_needs_its_history(fx, key):
    data, i0, i1 = fx
    k = i1 - 5
    a = sig.value(key, data.view(k), data.ok[k])
    assert np.isfinite(a[data.ok[k]]).sum() > 5
    cut = SimpleNamespace(**{n: getattr(data, n)[:k + 1] for n in ("sig_c", "raw_c", "raw_v", "adv", "ok")},
                          symbols=data.symbols, spy=data.spy, col=data.col)
    np.testing.assert_array_equal(sig.value(key, DailyView(cut, k), data.ok[k]), a)
    short = data.view(min(sig.ALL_NEEDS[key], 60) - 2)
    assert not np.isfinite(sig.value(key, short, data.ok[k])).any()


@pytest.mark.parametrize("key", SIGNALS)
def test_the_raw_values_order_the_stocks_as_the_rule_cards_do(fx, key):
    data, i0, i1 = fx
    ok = data.ok[i1]
    v = data.view(i1)
    a, b = _pct_rank(sig.value(key, v, ok), ok), _pct_rank(raw_signal(key, v, ok), ok)
    np.testing.assert_allclose(a, b)


# ------------------------------------------------------------------ the score


def test_equal_weights_by_place_are_the_rule_cards_score_to_the_bit(fx):
    data, _, i1 = fx
    v, ok = data.view(i1), data.ok[i1]
    for keys in (("trend_90",), ("mom_12_1", "calm")):
        np.testing.assert_array_equal(sig.score(keys, [1.0] * len(keys), "place", v, ok), signal_score(keys, v, ok))


def test_weights_are_shares_and_all_of_it_on_one_signal_is_that_signal(fx):
    data, _, i1 = fx
    v, ok = data.view(i1), data.ok[i1]
    a = [_pct_rank(raw_signal(k, v, ok), ok) for k in ("trend_90", "calm")]
    np.testing.assert_allclose(sig.score(("trend_90", "calm"), (75, 25), "place", v, ok), 0.75 * a[0] + 0.25 * a[1])
    np.testing.assert_allclose(sig.score(("trend_90", "calm"), (3, 1), "place", v, ok), 0.75 * a[0] + 0.25 * a[1])


def test_distance_rewards_a_lead_and_caps_an_outlier():
    n = 40
    c = np.tile(np.linspace(100, 101, 260)[:, None], (1, n))
    c[-1] = np.linspace(100, 102, n)
    c[-1, 7] = 400.0
    v, ok = view(c), np.ones(n, dtype=bool)
    d = sig.score(("above_avg_100",), (1,), "distance", v, ok)
    p = sig.score(("above_avg_100",), (1,), "place", v, ok)
    assert np.argmax(d) == np.argmax(p) == 7 and d[7] == sig.Z_MAX
    assert d[7] - np.sort(d)[-2] > 10 * (np.sort(d)[-2] - np.sort(d)[-3])
    same = sig.score(("above_avg_100",), (1,), "distance", view(np.full((260, 3), 5.0)), np.ones(3, dtype=bool))
    assert same.tolist() == [0.0, 0.0, 0.0]


# ------------------------------------------------------------------ the checks


def test_the_checks_at_their_levels():
    c = np.tile(np.linspace(90, 100, 260)[:, None], (1, 3))
    c[-40, 1] *= 1.25  # one jump up and back
    c[-30:, 2] *= 0.7  # a fall of 30% that stays
    v = view(c, adv=np.tile([[60e6, 49e6, 1e9]], (260, 1)))
    assert sig.check("price", 100.0, v).tolist() == [True, True, False]
    assert sig.check("traded", 50, v).tolist() == [True, False, True]
    assert sig.check("jump", 0.15, v).tolist() == [True, False, False]
    assert sig.check("average", 100, v).tolist() == [True, True, False]
    assert sig.check("near_high", 0.25, v).tolist() == [True, True, False]
    assert sig.check("rise_6m", 0, v).tolist() == [True, True, False]
    with pytest.raises(ValueError):
        sig.check("news", 1, v)


def test_rsi_is_wilders():
    c = walk()[-101:]
    d = np.diff(c[:, 1])
    a = b = None
    for i in range(14, 101):
        if a is None:
            a, b = np.clip(d[:14], 0, None).mean(), np.clip(-d[:14], 0, None).mean()
        if i < 100:
            a, b = (13 * a + max(d[i], 0)) / 14, (13 * b + max(-d[i], 0)) / 14
    assert sig.rsi(c)[1] == pytest.approx(100 - 100 / (1 + a / b))
    assert sig.rsi(np.linspace(1, 2, 101)[:, None])[0] == 100
    assert np.isnan(sig.rsi(np.full((101, 1), np.nan))[0])


def test_a_value_that_is_missing_never_passes():
    v = view(np.full((260, 2), np.nan), adv=np.full((260, 2), np.nan))
    for name in sig.CHECK_NEEDS:
        assert not sig.check(name, 100 if name == "average" else 0.5, v).any(), name


@pytest.mark.parametrize("n,needed,want", [(1, "all", 1), (1, "all_but_one", 1), (1, "any_3", 1), (2, "any_3", 2),
                                           (4, "all", 4), (4, "all_but_one", 3), (5, "any_3", 3)])
def test_how_many_must_pass(monkeypatch, n, needed, want):
    names = list(sig.CHECK_NEEDS)[:n]
    good = {}
    monkeypatch.setattr(sig, "check", lambda k, x, v: good[k])
    for hold in range(n + 1):
        good.update({k: np.array([i < hold]) for i, k in enumerate(names)})
        assert sig.passes([(k, 1.0) for k in names], needed, None).tolist() == [hold >= want]
    assert sig.passes((), needed, None) is None


# ------------------------------------------------------------------ in the rule


WIDE = {"own_signal": "trend_90", "enter_top_pct": 50, "exit_top_pct": 100, "market_filter": False, "trend_exit": False}


def test_a_check_stops_a_buy_and_never_sells(fx):
    data, i0, i1 = fx
    free, strict = own(WIDE).strategy, own({**WIDE, "check_near_high": 1}).strategy
    k = _day(strict, *fx, nth=2)
    a, b = _decide(free, data, k), _decide(strict, data, k)
    fit = strict.buyable(data.view(k))
    out = next(s for s in a.weights if not fit[data.col(s)])
    assert set(b.weights) and all(fit[data.col(s)] for s in b.weights) and out not in b.weights
    assert b.features["passed_checks"] < a.features["ranked"] and "passed_checks" not in a.features
    assert out in _decide(strict, data, k, [out]).weights  # held: judged by its place alone


def test_a_carried_buy_must_still_pass_the_checks(fx):
    from kaibot.engine.daily import carry_targets

    data, i0, i1 = fx
    strict = own({**WIDE, "check_near_high": 1}).strategy
    k = _day(strict, *fx, nth=2)
    fit, (_, ok, _) = strict.buyable(data.view(k)), strict.signals(data.view(k))
    has = ok & np.isfinite(data.raw_c[k - 1])
    good, bad = (data.symbols[int(np.flatnonzero(has & m)[0])] for m in (fit, ~fit))
    out, note = carry_targets(strict, strict.name, [(good, 5, "buy"), (bad, 5, "buy")], {}, data, k - 1, k, {})
    assert good in {t.symbol for t in out} and note["skipped"] == {bad: "not buyable: checks"}


def test_the_buy_band_is_the_top_of_those_that_pass(fx):
    data, *_ = fx
    s = own({**WIDE, "enter_top_pct": 20, "check_average": "100"}).strategy
    k = _day(s, *fx, nth=2)
    v = data.view(k)
    score, ok, _ = s.signals(v)
    order = mom.ranking(score, ok)
    best = [data.symbols[j] for j in order if s.buyable(v)[j]]
    assert _decide(s, data, k).features["buy"] == best[:int(np.ceil(0.2 * len(best)))]


def test_at_most_so_many_new_stocks_best_first(fx):
    data, *_ = fx
    s = own({**WIDE, "new_names_max": 3}).strategy
    k = _day(s, *fx)
    every = _decide(own(WIDE).strategy, data, k).features["buy"]
    assert _decide(s, data, k).features["buy"] == every[:3] and len(every) > 3
    assert _decide(s, data, k, every[:2]).features["buy"] == every[2:5]  # what it holds does not count


def test_the_profiles_settings_reach_the_rule():
    s = own({"own_signal": "calm", "own_signal_2": "busy", "own_signal_3": "low_beta", "own_weight": 50,
             "own_weight_2": 30, "own_weight_3": 20, "own_score": "distance", "check_price_min": 10,
             "check_traded_min": 100, "check_jump_max": 15, "check_average": "200", "check_near_high": 25,
             "check_rsi_max": 80, "check_rise_6m": True, "checks_needed": "all_but_one"}).strategy
    assert (s.signal_keys, s.weights, s.score, s.checks_needed) == (("calm", "busy", "low_beta"), (50, 30, 20),
                                                                   "distance", "all_but_one")
    assert dict(s.checks) == {"price": 10, "traded": 100, "jump": 0.15, "near_high": 0.25, "rsi": 80, "average": 200,
                              "rise_6m": 0}
    assert s.warmup == 253
    off = own({"own_signal": "calm", "own_signal_2": "none", "own_signal_3": "none", "own_weight": 50,
               "own_weight_2": 10, "own_score": "place", "check_price_min": None, "check_average": "none",
               "check_rise_6m": False, "checks_needed": "all", "trade_day": "wed", "new_names_max": None}).strategy
    assert off == own({"own_signal": "calm"}).strategy  # every default is the rule without it


@pytest.mark.parametrize("bad", [
    {"own_signal_3": "trend_90"}, {"own_signal_3": "rsi"}, {"own_weight": 0}, {"own_weight": "50"},
    {"own_weight": True},
    {"own_score": "best"}, {"check_price_min": 4}, {"check_traded_min": 20}, {"check_jump_max": 1},
    {"check_average": "90"}, {"check_average": 100}, {"check_near_high": 0}, {"check_rsi_max": 40},
    {"check_rise_6m": "yes"}, {"checks_needed": "some"}, {"trade_day": "sat"}, {"new_names_max": 0},
    {"new_names_max": 2.5}, {"schedule": "daily"}])
def test_a_bad_value_is_refused_never_clamped(bad):
    with pytest.raises(ValueError):
        own(bad)


def test_an_unused_signals_weight_is_not_read():
    assert own({"own_signal_2": "none", "own_weight_2": 90}).strategy.weights == ()
    assert set(pr.SIGNAL_FIELDS).isdisjoint(pr.RULE_FIELDS)


def test_it_trades_through_the_one_decision_core(fx):
    data, i0, i1 = fx
    r = own({**WIDE, "own_signal": "calm", "own_signal_2": "beats_market", "own_weight": 70, "own_weight_2": 30,
             "check_average": "200", "trade_day": "mon", "new_names_max": 4, "enter_top_pct": 30})
    run = run_daily(r.strategy, data, POL, i0, i1,
                    builder=r.builder)
    assert run.fills
    assert all(len(t.features["buy"]) <= 4 for t in run.targets.values())
    assert {data.day(i).weekday() for i in run.targets} <= {0, 1}


# ------------------------------------------------------------------ the decision days, for every rule


def weekdays(a=date(2026, 1, 1), n=520):
    return [d for d in (a + timedelta(i) for i in range(n)) if d.weekday() < 5 and d != date(2026, 9, 7)]


def fills(cadence, weekday=2):
    d = weekdays()
    return [y for x, y in zip(d, d[1:], strict=False) if mom.is_cadence_decision(cadence, x, y, weekday)]


def test_the_cadences():
    for w in range(5):
        week, two = fills("weekly", w), fills("two_weeks", w)
        assert set(two) < set(week) and {(b - a).days for a, b in zip(two, two[1:], strict=False)} <= {13, 14, 15}
        assert all(x.weekday() == w or x == date(2026, 9, 8) for x in week)
    q = fills("quarterly")
    assert [(x.year, x.month) for x in q] == [(2026, 4), (2026, 7), (2026, 10), (2027, 1), (2027, 4)]
    assert set(q) < set(fills("monthly"))


def test_every_rule_takes_them_and_the_registered_ones_keep_their_own():
    s = one({"schedule": "two_weeks", "trade_day": "fri", "new_names_max": 5}).strategy
    assert (s.cadence, s.weekday, s.new_names) == ("two_weeks", 4, 5)
    m = one({"rule": "mom_12_1_band", "schedule": "quarterly"}).strategy
    assert m.cadence == "quarterly"
    assert all(x.cadence is None and x.weekday == 2 and x.new_names is None for x in mom.VERSIONS.values())
    d = weekdays()
    fri = one({"trade_day": "fri"}).strategy  # the day alone, with the rule's own weekly rhythm
    assert [y for x, y in zip(d, d[1:], strict=False) if fri.decision_day(x, y)] == fills("weekly", 4)


def test_without_signals_it_still_decides_nothing():
    assert not OwnRule(cadence="weekly", weekday=0).decision_day(date(2026, 1, 2), date(2026, 1, 5))
