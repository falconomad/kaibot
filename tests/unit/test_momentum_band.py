"""M11 ticket 2.9 (#460): `trend_momentum_band`, docs/prereg/trend_momentum_band.md with Amendments 1 and 2. The ten
years are on the owner's Mac; the engine runs here are on the committed fixture."""

from __future__ import annotations

import json
import math
import sys
from datetime import date, timedelta

import numpy as np
import pytest

from kaibot.engine.config import ROOT
from kaibot.evaluation import research_runs as rr
from kaibot.strategies.base import Event
from kaibot.strategies.momentum import DailyContext, is_weekly_decision, ranking, week_number
from kaibot.strategies.momentum_band import NEIGHBOURS, TrendMomentumBand

sys.path.insert(0, str(ROOT / "scripts"))
import trend_momentum_band as script  # noqa: E402


@pytest.fixture(scope="module")
def fx():
    from kaibot.engine import daily_report as dr
    from kaibot.engine.daily import DailyData

    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    i0 = int(np.searchsorted(data.dates, np.datetime64(info["window"][0])))
    return data, i0, len(data.dates) - 1


def test_the_frozen_settings_and_neighbours():
    r = TrendMomentumBand()
    assert (r.n_tranches, r.enter_top, r.exit_top, r.market_filter, r.reg_window, r.max_names, r.atr_risk) == (
        4, 0.10, 0.20, True, 90, 30, 0.001)
    assert r.per_tranche == 8 and r.rule == "trend_momentum_band"
    assert set(NEIGHBOURS) == {"noband", "exit30", "onetranche", "twotranches", "nofilter"}
    assert all(n.tranches == {} for n in r.neighbours())
    with pytest.raises(ValueError):
        TrendMomentumBand(n_tranches=3)


def test_each_tranche_decides_in_its_own_slot_of_four_weeks():
    """Amendment 1, item 1: tranche t of n in the slot t x 4 / n; every tranche once every four weeks."""
    days = [date(2024, 1, 1) + timedelta(days=k) for k in range(7 * 16)]
    days = [d for d in days if d.weekday() < 5]
    for n, slots in ((4, {0, 1, 2, 3}), (2, {0, 2}), (1, {0})):
        r = TrendMomentumBand(n_tranches=n)
        seen = {}
        for prev, fill in zip(days, days[1:], strict=False):
            if r.decision_day(prev, fill):
                t = r.tranche_of(fill)
                assert week_number(fill) % 4 == t * 4 // n and is_weekly_decision(prev, fill)
                seen.setdefault(t, []).append(fill)
        assert {t * 4 // n for t in seen} == slots and len(seen) == n
        for fills in seen.values():  # once every four weeks
            assert all((b - a).days == 28 for a, b in zip(fills, fills[1:], strict=False))


def decide(r, data, k, held):
    fill = data.day(k + 1)
    return r.on_event(DailyContext(Event.AFTER_CLOSE, data.day(k), fill, data.view(k), dict(held)))


def test_a_tranche_enters_in_the_top_10_percent_and_holds_to_the_top_20(fx):
    data, i0, i1 = fx
    r = TrendMomentumBand(market_filter=False)
    ks = [k for k in range(i0, i1) if r.decision_day(data.day(k), data.day(k + 1))]
    t = decide(r, data, ks[0], {})
    v = data.view(ks[0])
    score, ok, _ = r.signals(v)
    order = ranking(score, ok)
    top10 = {v.symbols[j] for j in order[:math.ceil(0.10 * len(order))]}
    tr = t.features["tranche"]
    assert set(r.tranches[tr]) <= top10 and len(r.tranches[tr]) <= 8
    assert all(w == pytest.approx(1 / 4) for w in t.weights.values())  # one tranche holds each so far
    # later decisions of the same tranche keep a name while it is in the top 20%, never buy one below the top 10%
    same = [k for k in ks if r.tranche_of(data.day(k + 1)) == tr][1:3]
    for k in same:
        before = list(r.tranches[tr])
        decide(r, data, k, {})
        v = data.view(k)
        score, ok, sell_if = r.signals(v)
        order = ranking(score, ok)
        top20 = {v.symbols[j] for j in order[:math.ceil(0.20 * len(order))]}
        top10 = {v.symbols[j] for j in order[:math.ceil(0.10 * len(order))]}
        for s in r.tranches[tr]:
            assert s in top20 and (s in before or s in top10)


def test_weights_count_the_tranches_and_names_dropped_by_every_tranche_are_sold(fx):
    data, i0, i1 = fx
    r = TrendMomentumBand(market_filter=False)
    r.tranches = {0: ["P01", "P02"], 1: ["P01"], 2: [], 3: []}
    k = next(k for k in range(i0, i1) if r.decision_day(data.day(k), data.day(k + 1))
             and r.tranche_of(data.day(k + 1)) == 2)
    t = decide(r, data, k, {"P01": 10.0, "P02": 5.0, "P99": 1.0})
    assert t.weights["P01"] == pytest.approx(2 / 4) and t.weights["P02"] == pytest.approx(1 / 4)
    assert t.features["sell"] == {"P99": "rank"} and t.resize is True
    assert list(t.weights)[:2] == ["P01", "P02"]  # held names first


def test_no_new_buys_while_the_market_filter_is_off_not_even_of_a_stock_a_tranche_kept(fx, monkeypatch):
    """QA-Ops (#573), row 4: a stock a tranche chose but the builder could not buy stays in its list (Amendment 1,
    item 3); while SPY is not above its 200-day average it is not listed for purchase. Held names stay."""
    import kaibot.strategies.momentum_band as mb

    data, i0, i1 = fx
    r = TrendMomentumBand()
    k = next(k for k in range(i0, i1) if r.decision_day(data.day(k), data.day(k + 1)))
    v = data.view(k)
    score, ok, sell_if = r.signals(v)
    order = [j for j in ranking(score, ok).tolist() if sell_if(j) is None]
    top = [v.symbols[j] for j in order[:2]]
    t = r.tranche_of(data.day(k + 1))
    other = (t + 1) % 4
    r.tranches = {other: [top[1]], t: [top[0]]}
    monkeypatch.setattr(mb, "market_on", lambda spy: False)
    off = decide(r, data, k, {top[0]: 10.0})
    assert top[1] in r.tranches[other] and top[1] not in off.weights  # kept in its tranche, not bought
    assert top[0] in off.weights and set(off.weights) <= {top[0]}
    monkeypatch.setattr(mb, "market_on", lambda spy: True)
    r.tranches = {other: [top[1]], t: [top[0]]}
    on = decide(r, data, k, {top[0]: 10.0})
    assert top[1] in on.weights  # listed again once the filter is on
    off_rule = TrendMomentumBand(market_filter=False)  # the neighbour nofilter buys regardless
    off_rule.tranches = {other: [top[1]], t: [top[0]]}
    monkeypatch.setattr(mb, "market_on", lambda spy: False)
    assert top[1] in decide(off_rule, data, k, {top[0]: 10.0}).weights


def test_nothing_live_can_switch_it_on():
    """QA-Ops (#573): research only, in no live registry."""
    from kaibot.strategies import registry

    for reg in (getattr(registry, "MULTI_DAY", {}), getattr(registry, "STRATEGIES", {})):
        names = set(reg) | {getattr(x, "name", None) for x in (reg.values() if hasattr(reg, "values") else reg)}
        assert "trend_momentum_band" not in names


def test_through_the_engine_with_simbroker_on_the_fixture(fx):
    from kaibot.engine.daily import run_daily
    from kaibot.risk.profiles import load_profiles

    data, i0, i1 = fx
    pol = load_profiles()["balanced"]
    run = run_daily(TrendMomentumBand(), data, pol, i0, i1)
    assert run.fills and not run.refused and not run.ledger.overdrafts and run.cash_gap < 0.01
    assert not run.guards  # the pre-registered sizing: no outer guard cut
    assert max(r["positions"] for r in run.book.daily) <= 30


def test_the_script_on_the_fixture(tmp_path):
    trials = tmp_path / "t.jsonl"
    out = script.main(["--fixture", "--data", str(tmp_path), "--out", str(tmp_path / "o"), "--trials", str(trials),
                       "--control-runs", "20"])
    rows = [json.loads(x) for x in trials.read_text().splitlines()]
    assert sum(r["n_trials"] for r in rows) == 6 and len(rows) == 11
    rep = out["gate_v3_sleeve"]
    assert rep["tier"] == "evidence_based" and rep["rule"] == "trend_momentum_band"
    assert "20 runs, 2000 needed" in rep["marks"]["s3"]["why"]
    t = out["turnover_mark"]
    assert t["max_ratio"] == pytest.approx(2 / 3)
    assert t["met"] == (t["turnover"]["met"] and t["turnover_invested"]["met"])
    # Amendment 2: every run at cost model v2 and the 15:50 price (the stress fill at the open), decision 33's second
    # control judged, the reference on the same basis
    assert out["source"]["cost_model"] == "v2" and out["source"]["fill"] == "at_1550" and out["source"]["run_at"]
    assert {r["label"]: r["priced_at"] for r in out["rows"]}["rule|stress"] == "open"
    assert {r["priced_at"] for r in out["rows"] if r["label"] != "rule|stress"} == {"at_1550"}
    assert {r["cost_model"] for r in rows} == {"v2"} and out["control"]["own_volatility"]["p_value"] is not None
    assert not [x for x in rep["provisional_reasons"] if "fill" in x or "cost_model" in x]
    assert set(out["by_year"]) == {r["label"] for r in out["rows"]}


def test_at_the_closing_print_the_script_says_provisional(tmp_path):
    out = script.main(["--fixture", "--data", str(tmp_path), "--out", str(tmp_path / "o"), "--trials", "",
                       "--control-runs", "0", "--fill", "close"])
    assert any("fill is 'close'" in x for x in out["gate_v3_sleeve"]["provisional_reasons"])
    assert {r["priced_at"] for r in out["rows"]} == {"close", "open"}


def test_the_turnover_mark_needs_both_parts():
    """Amendment 2, item 6: a book half the size trades half as much over its equity without any band."""
    def row(a, b):
        return {"turnover": a, "turnover_invested": b, "avg_exposure_pct": 40.0}

    parent = row(12.0, 15.0)
    assert script.turnover_mark(row(8.0, 10.0), parent)["met"]  # exactly two thirds, twice
    half = script.turnover_mark(row(6.0, 15.0), parent)  # half the book, the same trading per dollar invested
    assert half["turnover"]["met"] and not half["turnover_invested"]["met"] and not half["met"]
    assert not script.turnover_mark(row(8.1, 9.0), parent)["met"]


# ---------------------------------------------------------------- the rule against a hand-worked case and an oracle


class Scored(TrendMomentumBand):
    """The rule with its scores given: 40 stocks S00.. ranked as `order` says (best first), some not buyable."""

    order: tuple = ()
    blocked: dict = {}

    def signals(self, v):
        score = np.zeros(40)
        for place, j in enumerate(self.order):
            score[j] = 40 - place
        return score, np.ones(40, dtype=bool), lambda j: self.blocked.get(j)


class View:
    symbols = [f"S{j:02d}" for j in range(40)]
    spy, k = 0, 0

    def __init__(self):
        self.d = self
        self._col = {s: j for j, s in enumerate(self.symbols)}

    def close(self, n):
        return np.ones((n, 40))


def ask(r, slot, held=()):
    fill = date(2024, 1, 3) + timedelta(weeks=(slot - week_number(date(2024, 1, 3))) % 4)  # a Wednesday
    assert week_number(fill) % 4 == slot
    return r.on_event(DailyContext(Event.AFTER_CLOSE, fill - timedelta(days=1), fill, View(),
                                   dict.fromkeys(held, 1.0)))


def names(*js):
    return [f"S{j:02d}" for j in js]


def test_a_cycle_worked_by_hand():
    """40 ranked stocks: the entry line is the 4th place (10%), the exit line the 8th (20%)."""
    r = Scored(market_filter=False)
    r.order = tuple(range(40))
    t = ask(r, 0)
    assert t.weights == dict.fromkeys(names(0, 1, 2, 3), 0.25)
    held = names(0, 1, 2, 3)
    # tranche 1, a week later: S04 and S05 pass S02 and S03, which stay with tranche 0
    r.order = (0, 1, 4, 5, 2, 3, *range(6, 40))
    t = ask(r, 1, held)
    assert t.weights == {"S00": 0.5, "S01": 0.5, "S02": 0.25, "S03": 0.25, "S04": 0.25, "S05": 0.25}
    held = names(0, 1, 2, 3, 4, 5)
    # tranche 0 again: S01 is 8th (kept), S02 9th (sold), S03 had a 15% day (sold), S00 and S09 lead
    r.order = (0, 9, 4, 5, 3, 6, 7, 1, 2, 8, *range(10, 40))
    r.blocked = {3: "gap"}
    t = ask(r, 0, held)
    assert r.tranches == {0: names(0, 1, 9, 4, 5), 1: names(0, 1, 4, 5)}
    assert t.weights == {"S00": 0.5, "S01": 0.5, "S04": 0.5, "S05": 0.5, "S09": 0.25}
    assert t.features["dropped"] == {"S02": "rank", "S03": "gap"} and t.features["sell"] == {"S02": "rank",
                                                                                          "S03": "rank"}
    # tranche 1 dropped nothing: a stock it holds that fell out of the top 20% waits for tranche 1's own week
    r.order = (9, 0, 5, 1, 2, 3, 6, 7, 4, 8, *range(10, 40))
    r.blocked = {}
    assert ask(r, 2, names(0, 1, 4, 5, 9)).weights["S04"] == 0.5  # 9th now, sold by nobody this week


def test_amendment_2_a_waiting_stock_is_not_listed_on_a_day_it_is_not_buyable():
    r = Scored(market_filter=False)
    r.order = tuple(range(40))
    ask(r, 0)  # tranche 0 chose S00 to S03; say the builder bought S00 and S01 only
    r.blocked = {2: "trend"}
    t = ask(r, 1, names(0, 1))
    assert "S02" not in t.weights and t.weights["S03"] == 0.5
    assert "S02" in r.tranches[0]  # it stays in its tranche's list
    r.blocked = {}
    assert ask(r, 2, names(0, 1)).weights["S02"] == 0.5  # tranches 0 and 2


def test_the_sizes_and_the_half_empty_book_of_amendment_2():
    """equity 100,000 x 0.1% x weight / ATR 2.0: 50 shares at full weight, 25 at a half, 12 at a quarter (12.5 rounded
    down). Eight stocks held by all four tranches at $100: 8 x 50 x 100 = 40% invested, however much cash is left."""
    from kaibot.engine.daily import momentum_builder
    from kaibot.risk.portfolio import Instrument
    from kaibot.risk.profiles import load_profiles
    from kaibot.strategies.base import TargetList

    b = momentum_builder(TrendMomentumBand(), load_profiles()["balanced"], 100.0)

    def shares(weights):
        t = TargetList("trend_momentum_band", date(2024, 1, 3), weights, sizing="atr_risk", resize=True)
        m = {s: Instrument(100.0, 2.0, s, can_open=True, adv20=1e9) for s in weights}
        return {s: q for (_, s), q in b.build([t], {}, m, equity=100_000.0, cash=100_000.0).targets.items()}

    assert shares({"A": 1.0, "B": 0.5, "C": 0.25}) == {"A": 50, "B": 25, "C": 12}
    full = shares(dict.fromkeys(names(*range(8)), 1.0))
    assert sum(full.values()) * 100.0 / 100_000.0 == pytest.approx(0.40)


def oracle_lists(data, i0, i1, *, enter, leave):
    """The tranches' lists of the whole fixture window, from the closes alone, written without the rule's code."""
    out, log = {t: [] for t in range(4)}, []
    c = data.sig_c
    for k in range(i0 - 1, i1):
        prev, fill = data.day(k), data.day(k + 1)
        monday = fill - timedelta(days=fill.weekday())
        if fill.weekday() < 2 or (prev >= monday and prev.weekday() >= 2):
            continue
        t = (monday - date(1969, 12, 29)).days // 7 % 4
        scored, bad = [], set()
        for j, s in enumerate(data.symbols):
            y = np.log(c[k - 89:k + 1, j])
            if not data.ok[k, j] or not np.isfinite(y).all():
                continue
            x = np.arange(90)
            slope = np.polyfit(x, y, 1)[0]
            scored.append((-(math.exp(250 * slope) - 1) * np.corrcoef(x, y)[0, 1] ** 2, j, s))
            moves = np.abs(c[k - 89:k + 1, j] / c[k - 90:k, j] - 1)
            if c[k, j] < c[k - 99:k + 1, j].mean() or moves.max() > 0.15:
                bad.add(s)
        ranked = [s for _, _, s in sorted(scored)]
        band = ranked[:math.ceil(leave * len(ranked))]
        keep = [s for s in out[t] if s in band and s not in bad]
        spy = c[k - 199:k + 1, data.spy]
        if spy[-1] > spy.mean():
            for s in ranked[:math.ceil(enter * len(ranked))]:
                if s not in keep and s not in bad and len(keep) < 8:
                    keep.append(s)
        out[t] = keep
        log.append((k, {a: list(b) for a, b in out.items() if b}))
    return log


def test_the_whole_fixture_window_against_an_independent_calculation(fx):
    data, i0, i1 = fx
    r, seen = TrendMomentumBand(), []
    for k in range(i0 - 1, i1):
        if r.decision_day(data.day(k), data.day(k + 1)):
            decide(r, data, k, {})
            seen.append((k, {a: list(b) for a, b in sorted(r.tranches.items()) if b}))
    want = oracle_lists(data, i0, i1, enter=0.10, leave=0.20)
    assert len(want) > 40 and any(lists for _, lists in want) and seen == want


def test_tomorrows_prices_change_nothing(fx):
    import copy

    data, i0, i1 = fx
    ks = [k for k in range(i0, i1) if TrendMomentumBand().decision_day(data.day(k), data.day(k + 1))][:12]
    later = copy.copy(data)
    later.sig_c, later.ok = data.sig_c.copy(), data.ok.copy()
    later.sig_c[ks[-1] + 1:] *= np.random.default_rng(1).uniform(0.3, 3.0, later.sig_c[ks[-1] + 1:].shape)
    later.ok[ks[-1] + 1:] = False
    a, b = TrendMomentumBand(market_filter=False), TrendMomentumBand(market_filter=False)
    for k in ks:
        assert decide(a, data, k, {}) == decide(b, later, k, {})
    assert a.tranches == b.tranches and any(a.tranches.values())


def test_a_store_without_minutes_is_refused_and_says_how_to_go_on(fx, tmp_path):
    from kaibot.engine import daily_report as dr

    with pytest.raises(SystemExit, match="--fill close"):
        rr.priced(fx[0], "at_1550", store_root=dr.FIXTURE, data_dir=tmp_path, end="2024-12-31")


def test_s6_3_the_sleeve_counts_its_own_run_in_s4(tmp_path):
    """S6-3 (#1567): the script judged the sleeve before appending its own rows, so S4's N missed this run's six
    configurations; on a family's first run S4 said "the run itself must be logged first". The rows now go in first."""
    trials = tmp_path / "t.jsonl"
    out = script.main(["--fixture", "--data", str(tmp_path), "--out", str(tmp_path / "o"), "--trials", str(trials),
                       "--control-runs", "20"])
    s4 = out["gate_v3_sleeve"]["marks"]["s4"]
    assert "must be logged first" not in s4["why"]
    assert s4["numbers"]["family_configurations"] >= 6


def test_s6_6_no_registry_is_for_the_fixture_only(tmp_path):
    """S6-6 (#1570): `--trials ''` on the store logged nothing; it is refused before any data is read."""
    with pytest.raises(SystemExit, match="fixture only"):
        script.main(["--data", str(tmp_path), "--trials", ""])
    assert list(tmp_path.iterdir()) == []
