"""Custom's own rule (`own_rule`, docs/prereg/addenda/own_rule.md; the owner, 23 Dec 2026: one builder).

- The signals are the rule cards' own code: the same scores as a `UserRule` with the same keys.
- Custom's settings act on it as on the other rules; the choice of signals is refused, never guessed.
- With the trend exit off that check is not made at all; on, a broken stock is neither bought nor kept.
- Without signals (a refused profile) it decides nothing: no buy and, above all, no sale of the whole book.
- Live, side runs and the past-prices test build it by the same function (`profile_rules.profile_rules`)."""

from __future__ import annotations

import numpy as np
import pytest
from test_profile_rules import DEFAULTS, POL, TM, _decide, _start, prof

from kaibot.engine import failsafe
from kaibot.engine import live_daily as ld
from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import run_daily
from kaibot.evaluation import side_runs as sr
from kaibot.strategies import registry
from kaibot.strategies.own_rule import OwnRule, signal_keys
from kaibot.strategies.user_rule import NEEDS, SIGNALS, UserRule

OWN = {"own_signal": "trend_90", "own_signal_2": "none"}


def own(settings=None, *, paper=True):
    s = {"rule": "own_rule", **(settings or {})}
    p = prof(s)
    p = type(p)(**{**p.__dict__, "effective": {**DEFAULTS, **OWN, **s}})
    (r,) = pr.profile_rules(p, TM, POL, "balanced", paper=paper)
    return r


@pytest.fixture(scope="module")
def fx():
    from kaibot.engine import daily_report as dr
    from kaibot.engine.daily import DailyData

    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    i0 = int(np.searchsorted(data.dates, np.datetime64(info["window"][0])))
    return data, i0, len(data.dates) - 1


def _day(s, data, i0, i1, nth=0):
    days = [k for k in range(max(i0, s.warmup), i1) if s.decision_day(data.day(k), data.day(k + 1))]
    return days[nth]


@pytest.mark.parametrize("keys", [(k,) for k in SIGNALS] + [("trend_90", "calm"), ("mom_12_1", "near_high")])
def test_the_scores_are_the_rule_cards_own(fx, keys):
    data, i0, i1 = fx
    s = own({"own_signal": keys[0], "own_signal_2": keys[1] if len(keys) > 1 else "none"}).strategy
    assert s.signal_keys == keys
    card = UserRule("user_rule_1", keys, 10, 20, "weekly", 2, True, "sp500", (), "x")
    v = data.view(_day(s, *fx))
    a, ok_a, _ = s.signals(v)
    b, ok_b, _ = card.signals(v)
    assert np.isfinite(a).any() and np.array_equal(a, b, equal_nan=True) and np.array_equal(ok_a, ok_b)


def test_no_choice_of_signal_is_what_the_dashboard_shows():
    s = own().strategy
    assert s.signal_keys == ("trend_90",) and s.name == "own_rule"
    assert (s.enter_top, s.exit_top, s.max_names, s.cadence, s.atr_risk) == (0.20, 0.20, 30, "weekly", 0.001)


def test_customs_settings_act_on_it():
    r = own({"enter_top_pct": 10, "exit_top_pct": 40, "max_names": 7, "schedule": "monthly", "market_filter": False,
             "atr_risk_pct": 0.2, "max_name_pct": 8})
    s = r.strategy
    assert (s.enter_top, s.exit_top, s.max_names, s.cadence, s.market_filter) == (0.10, 0.40, 7, "monthly", False)
    assert r.builder.k == pytest.approx(0.002) and r.builder.limits.max_name_pct == 8


@pytest.mark.parametrize("bad", [{"own_signal": "rsi"}, {"own_signal": None}, {"own_signal": ["calm"]},
                                 {"own_signal_2": "rsi"}, {"own_signal": "calm", "own_signal_2": "calm"},
                                 {"own_signal": "none"}])
def test_an_unknown_missing_or_doubled_signal_is_refused(bad):
    with pytest.raises(ValueError, match="signal"):
        own(bad)


def test_the_signal_settings_do_nothing_with_another_rule():
    (a,) = pr.profile_rules(prof({"max_names": 9}), TM, POL, "balanced", paper=True)
    (b,) = pr.profile_rules(prof({"max_names": 9, "own_signal": "calm"}), TM, POL, "balanced", paper=True)
    assert a.strategy == b.strategy and a.builder == b.builder


def test_the_warmup_covers_every_signal():
    assert signal_keys("calm", "none") == ("calm",)
    for k in SIGNALS:
        assert OwnRule(signal_keys=(k,)).warmup >= max(NEEDS[k], 200)


def test_trend_exit_on_never_buys_or_keeps_a_broken_stock_and_off_does_not_look(fx):
    data, i0, i1 = fx
    wide = {"own_signal": "calm", "enter_top_pct": 50, "exit_top_pct": 100, "market_filter": False}
    on, off = own(wide).strategy, own({**wide, "trend_exit": False}).strategy
    for n in range(6):
        k = _day(on, *fx, nth=n)
        _, ok, broken = on.signals(data.view(k))
        bad = [data.symbols[j] for j in np.flatnonzero(ok) if broken(int(j))]
        bought = set(_decide(off, data, k).weights)
        if bad and bought & set(bad):
            break
    else:
        raise AssertionError("no broken stock among the calm ones in the fixture")
    assert not set(_decide(on, data, k).weights) & set(bad)
    sym = sorted(bought & set(bad))[0]
    assert sym in _decide(on, data, k, [sym]).features["sell"]
    kept = _decide(off, data, k, [sym])
    assert sym in kept.weights and [x["code"] for x in kept.features["sell_when"][sym]] == ["rank"]


def test_without_signals_it_decides_nothing_at_all(fx):
    data, i0, i1 = fx
    s = registry.get("own_rule")
    assert s.signal_keys == ()
    held = [data.symbols[j] for j in np.flatnonzero(data.ok[i1 - 1])[:3]]
    for k in range(i1 - 8, i1):
        assert not s.decision_day(data.day(k), data.day(k + 1)) and _decide(s, data, k, held) is None
    score, ok, _ = s.signals(data.view(i1))
    assert not np.isfinite(score).any() and ok.any()


def test_it_trades_through_the_one_decision_core(fx):
    data, i0, i1 = fx
    r = own({"own_signal": "mom_12_1", "own_signal_2": "calm"})
    run = run_daily(r.strategy, data, POL, max(i0, r.strategy.warmup), i1, builder=r.builder)
    assert run.opened and not run.refused and {r.strategy.name} <= {"own_rule"}


def test_it_is_known_wherever_a_multi_day_rule_must_be():
    assert "own_rule" in failsafe.multi_day_names() and not failsafe.wants_stop("own_rule")
    assert not registry.may_run_on_paper("own_rule")  # only a Custom profile starts it, never a level's list
    assert registry.evidence("own_rule").status == "not_tested"


def test_the_session_runs_it_labelled_not_tested(tmp_path, monkeypatch):
    a = _start(tmp_path, monkeypatch, {"rule": "own_rule", "own_signal": "calm", "own_signal_2": "none"})
    (r,) = ld.for_engine(a.eng, a.load).rules
    assert r.name == "own_rule" and r.strategy.signal_keys == ("calm",)
    start = [e["payload"] for e in a.store.tables["event"] if e["type"] == "session_start"][0]
    assert [(x["strategy"], x["label"], x["experiment"]) for x in start["experiments"]] == [
        ("own_rule", "Custom paper run: not tested", False)]


def test_a_side_run_simulates_it():
    v = {"version": 1, "settings": {"rule": "own_rule", "own_signal": "calm"}, "nets_off": [],
         "effective": {**DEFAULTS, **OWN, "rule": "own_rule", "own_signal": "calm"}, "market_filter_off": False}
    rule, _, _ = sr.rule_for({"id": 1, "profile_id": 1, "kind": "custom"}, v, None)
    assert rule.name == "own_rule" and rule.strategy.signal_keys == ("calm",)
