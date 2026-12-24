"""M38 B2 (#1906, decision 31 G3): the market filter per run (Flexible and Custom).

- The engine reads the flag from the run's profile at the open only (point-in-time; a version saved later applies
  from the next session): `session_start` and the heartbeat name it.
- Only Flexible and Custom may switch it off; Kaibo default and Guided always run with it (a stray `false` in their
  answer is ignored: fail safe = filter on).
- Filter on = today's decisions unchanged (the rule object is the registered one, so profiles 1 and 2 replay
  diff zero); filter off = the pre-registered `nofilter` neighbour of the rule (docs/prereg/trend_momentum.md
  section 3, addendum docs/prereg/addenda/trend_momentum_nofilter_profile.md) under the rule's own name, and it
  buys while SPY is below its 200-day average.
- The no-filter variant's engine + SimBroker replay logs its trial row (`kaibot.engine.research`'s neighbour row).
"""

from __future__ import annotations

import json
from dataclasses import fields

import numpy as np
import pytest
from test_engine_reads_run_profile import _account, _answer, _ev

import kaibot.strategies.momentum as mom
from kaibot.engine import live_daily as ld
from kaibot.engine import run_profile as rp
from kaibot.engine.config import ROOT
from kaibot.risk.profiles import load_profiles
from kaibot.strategies import registry
from kaibot.strategies.base import Event
from kaibot.strategies.momentum import DailyContext

POL = load_profiles()["balanced"]


def _flex(off: bool, kind: str = "flexible", version: int = 1):
    s = {"market_filter": False} if off else {}
    return {**_answer(1, kind=kind, version=version, settings=s), "effective": {"level": "balanced",
                                                                               "market_filter": not off}}


# ------------------------------------------------------------------ the profile


@pytest.mark.parametrize(("kind", "off", "want"), [("flexible", True, True), ("custom", True, True),
                                                   ("flexible", False, False), ("custom", False, False),
                                                   ("guided", True, False), ("default", True, False)])
def test_only_flexible_and_custom_switch_the_filter_off(kind, off, want):
    assert rp.parse(_flex(off, kind), 1).filter_off() is want


def test_the_filter_is_engine_read():
    assert "market_filter" in rp.ENGINE_READS


# ------------------------------------------------------------------ the rules


def test_filter_on_is_the_registered_rule_object_itself():
    for mf in (None, True):
        (r,) = ld.rules_for(("trend_momentum",), POL, "balanced", market_filter=mf)
        assert r.strategy is registry.get("trend_momentum")


@pytest.mark.parametrize("name", ["trend_momentum", "mom_12_1_band"])
def test_filter_off_is_the_preregistered_nofilter_neighbour_under_the_rules_own_name(name):
    (r,) = ld.rules_for((name,), POL, "balanced", market_filter=False)
    s = r.strategy
    assert s.name == name and s.market_filter is False  # the run's sleeves and orders stay the rule's
    if name == "trend_momentum":
        nb = next(n for n in mom.neighbours(name) if n.name == f"{name}~nofilter")
        for f in fields(s):
            if f.name != "name":
                assert getattr(s, f.name) == getattr(nb, f.name), f.name
    (base,) = ld.rules_for((name,), POL, "balanced")
    assert r.builder.limits == base.builder.limits  # the book is not touched by the filter


def test_a_rule_without_the_filter_is_left_as_registered():
    s = registry.get("mom_12_1_band_nofilter")
    (r,) = ld.rules_for(("mom_12_1_band_nofilter",), POL, "balanced", market_filter=False)
    assert r.strategy is s


@pytest.fixture(scope="module")
def fx():
    from kaibot.engine import daily_report as dr
    from kaibot.engine.daily import DailyData

    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    i0 = int(np.searchsorted(data.dates, np.datetime64(info["window"][0])))
    return data, i0, len(data.dates) - 1


def _decide(r, data, k):
    return r.on_event(DailyContext(Event.AFTER_CLOSE, data.day(k), data.day(k + 1), data.view(k), {}))


def test_filter_off_buys_while_spy_is_below_its_200_day_average_and_on_does_not(fx, monkeypatch):
    data, i0, i1 = fx
    on = registry.get("trend_momentum")
    (r_off,) = ld.rules_for(("trend_momentum",), POL, "balanced", market_filter=False)
    k = next(k for k in range(i0, i1) if on.decision_day(data.day(k), data.day(k + 1)))
    monkeypatch.setattr(mom, "market_on", lambda spy, n=200: False)  # SPY below its 200-day average
    assert _decide(on, data, k).features["buy"] == []
    assert _decide(r_off.strategy, data, k).features["buy"]
    monkeypatch.setattr(mom, "market_on", lambda spy, n=200: True)  # above: the two decide the same
    a, b = _decide(on, data, k), _decide(r_off.strategy, data, k)
    assert a.weights == b.weights and a.features["buy"] == b.features["buy"]


def test_filter_on_decisions_are_unchanged_over_the_fixture(fx):
    """Profiles 1 and 2 (and 3/4 with the filter on): every decision of the fixture window is today's."""
    data, i0, i1 = fx
    reg = registry.get("trend_momentum")
    (r,) = ld.rules_for(("trend_momentum",), POL, "balanced", market_filter=None)
    for k in range(i0, i1):
        if reg.decision_day(data.day(k), data.day(k + 1)):
            a, b = _decide(reg, data, k), _decide(r.strategy, data, k)
            assert a.weights == b.weights


# ------------------------------------------------------------------ the engine at the open


def test_flexible_with_the_filter_off_runs_the_rules_without_it_and_says_so(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = {**_flex(True), "run_id": a.rid}
    a.ticks(a.open1, 0, 2)
    (start,) = _ev(a, "session_start")
    assert start["market_filter"] == "off" and start["nets_off"] == [] and start["relaxed"] == []
    assert a.eng.profile_market_filter() is False
    (r,) = ld.for_engine(a.eng, a.load).rules
    assert r.name == "trend_momentum" and r.strategy.market_filter is False
    assert a.eng.trading_detail()["profile"] == {"id": 7, "kind": "flexible", "version": 1, "market_filter": "off"}


def test_the_filter_follows_the_version_in_force_at_the_next_open(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = {**_flex(False), "run_id": a.rid}
    a.ticks(a.open1, 0, 2)
    daily = ld.for_engine(a.eng, a.load)
    assert daily.rules[0].strategy.market_filter is True
    a.answer = {**_flex(True, version=2), "run_id": a.rid}  # saved during the session: not read until the next open
    a.ticks(a.open1, 2, 5)
    assert daily.rules[0].strategy.market_filter is True
    a.after_close(a.open1)
    a.ticks(a.open2, 0, 2)
    assert daily.rules[0].strategy.market_filter is False
    assert _ev(a, "session_start")[-1]["market_filter"] == "off"


def test_guided_never_switches_the_filter_off(tmp_path, monkeypatch):
    a = _account(tmp_path, monkeypatch)
    a.answer = {**_flex(True, kind="guided"), "run_id": a.rid}
    a.ticks(a.open1, 0, 2)
    assert _ev(a, "session_start")[0]["market_filter"] == "on"
    assert a.eng.profile_market_filter() is None


def test_no_profile_says_nothing_about_a_profile(tmp_path, monkeypatch):
    from test_m10_book_loop import LiveAccount

    a = LiveAccount(tmp_path, monkeypatch)
    a.ticks(a.open1, 0, 2)
    assert "market_filter" not in _ev(a, "session_start")[0]
    assert "profile" not in a.eng.trading_detail() and a.eng.profile_market_filter() is None


# ------------------------------------------------------------------ the replay and its trial row


def test_the_nofilter_replay_logs_its_trial_row(tmp_path):
    from kaibot.engine import daily_report as dr

    m, info = dr.load_fixture(dr.FIXTURE)
    trials = tmp_path / "trials.jsonl"
    dr.report("trend_momentum", m, info, universe="fixture", level="balanced", control_runs=0, trials=trials,
              prereg={"file": "docs/prereg/trend_momentum.md", "sha256": "x"})
    rows = [json.loads(ln) for ln in trials.read_text().splitlines()]
    (nf,) = [r for r in rows if r["params"]["spec"] == "trend_momentum~nofilter"]
    assert nf["variant"] == "engine_simbroker" and nf["n_trials"] == 1 and nf["strategy"] == "trend_momentum"
    assert nf["params"]["kind"] == "neighbour" and nf["metrics"]["trades"] > 0


def test_the_addendum_is_committed_and_names_the_variant_the_family_and_the_label():
    t = (ROOT / "docs" / "prereg" / "addenda" / "trend_momentum_nofilter_profile.md").read_text()
    for must in ("nofilter", "trend_momentum~nofilter", "family", "custom", "Flexible", "not tested",
                 "never a paper experiment"):
        assert must in t, must
