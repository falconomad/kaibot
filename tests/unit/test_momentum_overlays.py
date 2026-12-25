"""Engine audit A1 section 8, candidates 2 and 3: the reduce-only sizes on `trend_momentum`
(docs/prereg/trend_momentum_volcap.md, trend_momentum_riskshare.md). Made-up prices and the committed fixture only."""

from __future__ import annotations

import copy
import dataclasses
import json
import math
from datetime import date

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from kaibot.engine.daily import momentum_builder, run_daily
from kaibot.evaluation import mtm
from kaibot.evaluation import overlay_tests as ot
from kaibot.evaluation.diagnostics import expected_shortfall
from kaibot.risk.portfolio import Instrument
from kaibot.risk.profiles import load_profiles
from kaibot.strategies import momentum_overlays as mo
from kaibot.strategies.base import TargetList
from kaibot.strategies.momentum import TrendMomentum

POL = load_profiles()["balanced"]
RULE = TrendMomentum()


@pytest.fixture(scope="module")
def fx():
    from kaibot.engine import daily_report as dr
    from kaibot.engine.daily import DailyData

    m, info = dr.load_fixture(dr.FIXTURE)
    data = DailyData.from_market(m)
    return data, int(np.searchsorted(data.dates, np.datetime64(info["window"][0]))), len(data.dates) - 1


def parent():
    return momentum_builder(RULE, POL, 100.0)


# ---------------------------------------------------------------- the arithmetic


def test_book_volatility_by_hand():
    """Two stocks at 50% and 25%: the book's returns are 1.0%, -0.5%, 1.0%; their deviation is 0.8660%."""
    r = np.array([[0.01, 0.02], [-0.02, 0.02], [0.03, -0.02]])
    book = np.array([0.01, -0.005, 0.01])
    assert r @ [0.5, 0.25] == pytest.approx(book)
    assert mo.book_vol(r, np.array([0.5, 0.25]), 3) == pytest.approx(0.00866025 * math.sqrt(252), rel=1e-6)
    assert mo.book_vol(r, np.array([0.5, 0.25]), 2) == pytest.approx(0.0106066 * math.sqrt(252), rel=1e-5)


def test_a_missing_return_is_the_other_stocks_mean():
    r, filled = mo.book_returns(np.array([[100.0, 10.0, 50.0], [110.0, np.nan, 51.0]]))
    assert r[0] == pytest.approx([0.10, 0.06, 0.02]) and filled == pytest.approx(1 / 3)
    assert mo.book_returns(np.full((2, 2), np.nan))[0].tolist() == [[0.0, 0.0]]


def slow_ledoit_wolf(r):
    """The 2004 paper's formulas written out with loops."""
    t, n = r.shape
    y = r - r.mean(axis=0)
    s = [[sum(y[k, i] * y[k, j] for k in range(t)) / t for j in range(n)] for i in range(n)]
    corr = [s[i][j] / math.sqrt(s[i][i] * s[j][j]) for i in range(n) for j in range(i + 1, n)]
    rbar = sum(corr) / len(corr)
    f = [[s[i][i] if i == j else rbar * math.sqrt(s[i][i] * s[j][j]) for j in range(n)] for i in range(n)]
    pi = [[sum((y[k, i] * y[k, j] - s[i][j]) ** 2 for k in range(t)) / t for j in range(n)] for i in range(n)]

    def theta(a, i, j):
        return sum((y[k, a] ** 2 - s[a][a]) * (y[k, i] * y[k, j] - s[i][j]) for k in range(t)) / t

    rho = sum(pi[i][i] for i in range(n)) + sum(
        rbar / 2 * (math.sqrt(s[j][j] / s[i][i]) * theta(i, i, j) + math.sqrt(s[i][i] / s[j][j]) * theta(j, i, j))
        for i in range(n) for j in range(n) if i != j)
    gamma = sum((f[i][j] - s[i][j]) ** 2 for i in range(n) for j in range(n))
    d = max(0.0, min(1.0, (sum(map(sum, pi)) - rho) / gamma / t))
    return np.array([[d * f[i][j] + (1 - d) * s[i][j] for j in range(n)] for i in range(n)]), d


def test_the_shrinkage_is_the_papers():
    rng = np.random.default_rng(3)
    r = rng.standard_normal((40, 5)) @ rng.standard_normal((5, 5)) * 0.01
    cov, d = mo.ledoit_wolf(r)
    want, dw = slow_ledoit_wolf(r)
    assert 0 < d < 1 and d == pytest.approx(dw) and cov == pytest.approx(want)
    assert np.diag(cov) == pytest.approx(r.var(axis=0))  # the variances are left as they are
    assert mo.ledoit_wolf(r[:, :1])[0] == pytest.approx(r[:, :1].var())  # one stock: the sample


def test_risk_shares_by_hand_and_the_cut():
    """Weights .5 and .5, variances 4 and 1, covariance 0: 80% and 20% of the risk."""
    assert mo.risk_shares(np.array([.5, .5]), np.diag([4.0, 1.0])) == pytest.approx([0.8, 0.2])
    cov, w = np.diag([25.0, 1, 1, 1, 1]), np.full(5, 0.2)  # the first carries 25/29; the limit is 2/5
    got = mo.cut_to_share(w, cov)
    assert (got[1:] == w[1:]).all() and got[0] < w[0]
    assert mo.risk_shares(got, cov)[0] == pytest.approx(0.4, rel=2e-3)
    assert got[0] == pytest.approx(0.2 * math.sqrt((4 * 0.4 / 0.6) / 25), rel=2e-3)  # x25 / (x25 + 4) = 0.4
    assert (mo.cut_to_share(w[:2], cov[:2, :2]) == w[:2]).all()  # 2 / N is all of it: nothing to cut
    assert (mo.cut_to_share(w, np.eye(5)) == w).all()


@settings(max_examples=150, deadline=None)
@given(st.integers(0, 10_000), st.integers(1, 30), st.sampled_from([1.5, 2.0, 3.0]))
def test_property_the_cut_only_cuts_and_ends_at_the_limit(seed, n, multiple):
    rng = np.random.default_rng(seed)
    own = rng.standard_normal((120, n)) * rng.uniform(.2, 5, n)
    r = 0.01 * (rng.standard_normal((120, 1)) * rng.uniform(0, 2) + own)
    cov, _ = mo.ledoit_wolf(r)
    w = rng.uniform(0.001, 0.15, n)
    got = mo.cut_to_share(w, cov, multiple)
    assert (got <= w).all() and (got > 0).all()
    if multiple / n < 1:
        assert mo.risk_shares(got, cov).max() <= multiple / n * (1 + 2 * mo.SHARE_TOL)


# ---------------------------------------------------------------- the builder: never above the parent


SHAPES = [mo.VolCap(), mo.VolCap(cap=0.02), mo.VolCap(windows=(60,)), mo.RiskShare(), mo.RiskShare(multiple=1.05)]


class Prices:
    """The few things the builder reads of DailyData, on made-up closes."""

    def __init__(self, seed: int, n: int, days: int = 200, split_at=None):
        rng = np.random.default_rng(seed)
        common = rng.standard_normal((days, 1)) * rng.uniform(0, 0.02)
        r = common + rng.standard_normal((days, n)) * rng.uniform(0.003, 0.04, n)
        self.c = 50 * np.exp(np.cumsum(r, axis=0))
        self.symbols = [f"S{j}" for j in range(n)]
        self.splits = split_at or {}

    def col(self, s):
        return self.symbols.index(s)

    def index_of(self, d):
        return d.toordinal() - date(2020, 1, 1).toordinal()

    def split_at(self, i, j):
        return self.splits.get((i, j), 1.0)

    def view(self, k):
        this = self

        class V:
            def close(self, n):
                return this.c[k - n + 1:k + 1]
        return V()


@settings(max_examples=120, deadline=None)
@given(st.integers(0, 10_000), st.integers(1, 34), st.sampled_from(range(len(SHAPES))), st.booleans(),
       st.floats(0.3, 1.0))
def test_property_no_stock_and_no_total_above_the_parents(seed, n, which, resize, filled):
    """A chain of decisions with partly filled purchases, sales and prices that move: at each one, every stock and the
    whole book are at most what the parent's own code gives on the same account, and the caps and the cash hold."""
    rng = np.random.default_rng(seed)
    data = Prices(seed, n)
    b, plain = mo.overlay(parent(), data, SHAPES[which]), parent()
    cash, held = 100_000.0, {}
    for step, k in enumerate(range(150, 180, 5)):
        px = data.c[k]
        eq = cash + sum(q * px[data.col(s)] for s, q in held.items())
        market = {s: Instrument(float(px[j]), float(px[j] * (0.01 + 0.04 * ((j * 7) % 5) / 5)), f"sec{j % 4}")
                  for j, s in enumerate(data.symbols)}
        names = [s for s in data.symbols if rng.random() < 0.7]
        order = [s for s in names if s in held] + [s for s in names if s not in held]
        tl = TargetList("r", date.fromordinal(date(2020, 1, 1).toordinal() + k + 1), {s: 1.0 for s in order},
                        resize=resize)
        got = b.build([tl], {("r", s): q for s, q in held.items()}, market, equity=eq, cash=cash)
        if step == 0:
            want = plain.build([tl], {}, market, equity=eq, cash=cash)
            assert b.log[-1]["parent"] == {s: q for (_, s), q in want.targets.items() if q > 0}
        up = b.log[-1]["parent"]
        mine = {s: q for (_, s), q in got.targets.items() if q > 0}
        assert set(mine) == set(up) and all(1 <= mine[s] <= up[s] for s in up)
        assert sum(q * px[data.col(s)] for s, q in mine.items()) <= sum(
            q * px[data.col(s)] for s, q in up.items()) + 1e-6
        if step == 0:
            assert sum(q * px[data.col(s)] for s, q in mine.items()) <= 0.97 * eq
        assert all(got.targets[k_] == 0 for k_ in got.sequence if k_[1] in held and k_[1] not in tl.weights)
        assert {k_: got.targets[k_] - held.get(k_[1], 0) for k_ in got.sequence} == got.orders
        now = {}
        for s, q in mine.items():
            bought = q - held.get(s, 0)
            now[s] = held.get(s, 0) + (int(bought * filled) if bought > 0 else bought)
        cash = eq - sum(q * px[data.col(s)] for s, q in now.items())
        assert cash >= -1e-6
        held = {s: q for s, q in now.items() if q > 0}


def test_the_parents_book_is_carried_as_weights_not_as_the_cut_one():
    """Half is held of a parent's 100 shares at $10 in a $10,000 account. A 2:1 split and a rise to $6 (from $5): the
    parent's account made $200, ours $100. Its 200 shares are then 1,200 / 10,200 of it, so of our 10,100: 198."""
    data = Prices(1, 1, split_at={(12, 0): 2.0})
    b = mo.overlay(parent(), data, mo.VolCap())
    b.memory.session, b.memory.names = 10, {"S0": (100, 50, 10.0)}
    assert b._parents(13, {"S0": 100}, {"S0": 6.0}, 10_100.0) == {"S0": 198}
    b.memory.names = {"S0": (100, 100, 10.0)}  # never cut: what is held, whatever happened
    assert b._parents(13, {"S0": 137}, {"S0": 6.0}, 10_100.0) == {"S0": 137}
    b.memory.names = {"S0": (100, 50, 10.0)}  # half of the purchase filled: the parent's too
    assert b._parents(11, {"S0": 25}, {"S0": 10.0}, 10_000.0) == {"S0": 50}


def test_the_cap_takes_the_higher_volatility_and_whole_shares_by_hand():
    """One stock, 90% of the account, that moved 1% a day up and down for 40 sessions and 2% for the last 20. Its
    60-day volatility (22.6%) is below its 20-day one (32.6%), and 0.9 of the higher one is the forecast."""
    moves = np.r_[np.tile([0.01, -0.01], 20), np.tile([0.02, -0.02], 10)]
    calm = np.r_[np.tile([0.02, -0.02], 10), np.tile([0.01, -0.01], 20)]
    for r in (moves, calm):  # the other way round the 60-day one is higher
        closes = np.r_[1.0, np.cumprod(1 + r)][:, None]
        book = mo.Book(("A",), np.array([900.0]), np.array([1.0]), 1000.0, lambda n, c=closes: c[-n:], ("x",), 100)
        v20, v60 = (0.9 * np.std(r[-n:], ddof=1) * math.sqrt(252) for n in (20, 60))
        assert (v20 > v60) == (r is moves)
        got, note = mo.VolCap()(book)
        assert note["forecast"] == pytest.approx(max(v20, v60))
        assert got.tolist() == [math.floor(900 * 0.15 / max(v20, v60))]
        assert mo.VolCap(cap=0.5)(book)[0].tolist() == [900]  # calm enough: the parent's
        assert mo.VolCap(cap=1e-6)(book)[0].tolist() == [1]  # never out of a stock the parent holds
        assert mo.VolCap()(dataclasses.replace(book, past=59))[1]["forecast"] is None


def test_the_reference_split_by_hand():
    closes = np.cumprod(1 + np.outer(np.tile([0.01, -0.01], 31), [1.0, 2.0]), axis=0)
    book = mo.Book(("A", "B"), np.array([10.0, 60.0]), np.array([10.0, 5.0]), 10_000.0,
                   lambda n: closes[-n:], ("x", "y"), 100)
    assert mo.SameDollars("equal")(book)[0].tolist() == [20, 40]  # $400 in all: $200 each
    assert mo.SameDollars("inverse_volatility")(book)[0].tolist() == pytest.approx([26, 26], abs=1)  # 2 to 1
    big = mo.Book(tuple("ABCD"), np.full(4, 200.0), np.full(4, 10.0), 10_000.0, lambda n: None, ("x",) * 4, 100)
    assert mo.SameDollars("equal")(big)[0].tolist() == [100] * 4  # 15% a name, then 40% for the one sector


# ---------------------------------------------------------------- through the engine


def go(fx, shape, data=None):
    d, i0, i1 = fx
    d = data or d
    b = None if shape is None else mo.overlay(parent(), d, shape)
    return run_daily(RULE, d, POL, i0, i1, builder=b, cost_model="v2"), b


def test_without_a_cut_the_account_is_the_parents_to_the_cent(fx):
    plain, _ = go(fx, None)
    same, b = go(fx, mo.VolCap(cap=99.0))
    assert plain.fills == same.fills and plain.book.daily == same.book.daily and plain.fills and b.log


@pytest.mark.parametrize("shape", [mo.VolCap(cap=0.05), mo.RiskShare(multiple=1.1)])
def test_a_cut_runs_clean_through_the_engine_and_holds_less(fx, shape):
    plain, _ = go(fx, None)
    run, b = go(fx, shape)
    assert run.fills and not run.refused and not run.rejected and run.cash_gap < 0.01 and not run.guards
    assert not run.ledger.overdrafts
    assert all(row["target"][s] <= q for row in b.log for s, q in row["parent"].items())
    assert any(row["target"] != row["parent"] for row in b.log)
    exposure = [np.mean([r["exposure"] for r in x.book.daily]) for x in (run, plain)]
    assert exposure[0] < exposure[1]


def test_no_look_ahead(fx):
    """Every price and volume after session k replaced: the decisions for sessions up to k + 1 are the same."""
    data, i0, i1 = fx
    decided = [r["i"] for r in go(fx, mo.VolCap(cap=0.05))[1].log]
    k = decided[len(decided) // 2] - 1  # the close a decision reads; its orders go out in the session after
    noisy = copy.copy(data)
    rng = np.random.default_rng(0)
    for f in ("sig_c", "sig_h", "sig_l", "raw_o", "raw_c", "raw_h", "raw_l", "raw_v", "sig_unfilled_c"):
        a = getattr(data, f).copy()
        a[k + 1:] *= np.exp(rng.normal(0, 0.2, a[k + 1:].shape))
        setattr(noisy, f, a)
    noisy.__post_init__()
    for shape in (mo.VolCap(cap=0.05), mo.RiskShare(multiple=1.1)):
        a, b = go(fx, shape)[1].log, go(fx, shape, noisy)[1].log
        early = [r for r in a if r["i"] <= k + 1]
        assert len(early) > 3 and early == [r for r in b if r["i"] <= k + 1]
        assert a != b


def test_nothing_live_knows_the_overlays():
    from kaibot.engine.config import ROOT

    for f in (ROOT / "src" / "kaibot").rglob("*.py"):
        if f.name not in ("momentum_overlays.py",):
            assert "momentum_overlays" not in f.read_text(), f


def test_the_frozen_settings():
    assert mo.VolCap() == mo.VolCap(cap=0.15, windows=(20, 60)) and mo.RiskShare() == mo.RiskShare(2.0, 120)
    assert set(mo.VOLCAP_NEIGHBOURS) == {"cap12", "cap18", "long60"}
    assert set(mo.RISKSHARE_NEIGHBOURS) == {"share150", "share300", "window250"}
    assert (ot.ES_CUT, ot.ACTIVE_WORSE, ot.ERROR_BETTER, ot.TURNOVER_MORE, ot.CUTS_MIN) == (-.1, -.01, .1, 1.2, .05)
    assert (ot.DRAWS, ot.SEED, ot.DECISION_BLOCK, ot.AHEAD, ot.TAIL) == (2000, 16, 8.0, 20, 0.95)


# ---------------------------------------------------------------- the paired tests


def test_the_tail_test_against_a_known_answer():
    rng = np.random.default_rng(5)
    p = rng.standard_t(5, 1000) * 0.01
    rows = mtm.stationary_indices(1000, 1000, 200, 20.0, np.random.default_rng(16))
    assert ot.shortfall_rows(p[None, :])[0] == pytest.approx(expected_shortfall(p, level=0.95))
    assert ot.shortfall_rows(p[None, :990])[0] == pytest.approx(expected_shortfall(p[:990], level=0.95))
    half = ot.paired_tail(p / 2, p, rows)  # half the book: exactly half the shortfall in every draw
    assert half["es_change"] == pytest.approx(-0.5) and half["es_interval"] == pytest.approx([-0.5, -0.5])
    none = ot.paired_tail(p, p, rows)
    assert none["es_change"] == 0 and none["dd_change"] == 0
    assert ot.volcap_marks(none, {"active_change": 0.0}, {"no_better": False})["outcome"] == "rejected"
    assert ot.volcap_marks(half, {"active_change": -0.005}, {"no_better": False})["outcome"] == "not rejected"
    worse = ot.volcap_marks(half, {"active_change": -0.011}, {"no_better": False})
    assert worse["marks"]["active_return_over_a_point_worse"]
    wide = {**half, "es_interval": [-0.3, 0.01]}
    assert ot.volcap_marks(wide, {"active_change": 0.0}, {"no_better": False})["marks"]["interval_not_below_zero"]
    # Amendment 1: holding less, without any timing, does the same: rejected
    got = ot.volcap_marks(half, {"active_change": 0.0}, {"no_better": True})
    assert got["outcome"] == "rejected" and got["marks"]["no_better_than_holding_less"]
    got = ot.paired_active(p + 0.0001, p, rows)
    assert got["active_change"] == pytest.approx(0.0252) and got["active_interval"] == pytest.approx([0.0252] * 2)


def test_the_forecast_test_by_hand():
    got = ot.forecast_test([0.10, 0.20], {"shrunk": [0.12, 0.20], "atr_sum": [0.14, 0.24],
                                         "past_60_days": [0.13, 0.20]})
    assert got["error"] == pytest.approx({"shrunk": 0.01, "atr_sum": 0.04, "past_60_days": 0.015})
    assert got["bias"]["atr_sum"] == pytest.approx(0.04) and got["improvement"] == pytest.approx(0.75)
    assert ot.riskshare_marks(got, 1.2, 0.05)["outcome"] == "not rejected"
    assert ot.riskshare_marks(got, 1.21, 0.5)["outcome"] == "rejected"
    assert ot.riskshare_marks(got, 1.0, 0.049)["outcome"] == "no effect"
    assert ot.riskshare_marks({**got, "improvement": 0.09}, 1.0, 0.5)["outcome"] == "rejected"
    assert ot.riskshare_marks({"improvement": None, "error": {}}, 1.0, 0.5)["outcome"] == "rejected"
    # Amendment 1: no better than the book's own past 60 days (here: exactly as good) is rejected
    same = {**got, "error": {**got["error"], "past_60_days": got["error"]["shrunk"]}}
    assert ot.riskshare_marks(same, 1.0, 0.5)["marks"]["no_better_than_the_past_60_days"]
    net = [0.5] + [0.01, -0.01] * 10
    assert ot.realised(net, 0) == pytest.approx(np.std(net[1:], ddof=1) * math.sqrt(252))
    assert ot.realised(net, 1) is None  # not all twenty sessions are there


# ---------------------------------------------------------------- the script, on the committed fixture


@pytest.fixture(scope="module")
def script():
    import sys

    from kaibot.engine.config import ROOT

    sys.path.insert(0, str(ROOT / "scripts"))
    import trend_momentum_overlay

    return trend_momentum_overlay


@pytest.mark.parametrize("rule", ["trend_momentum_volcap", "trend_momentum_riskshare"])
def test_the_script_logs_four_trials_first_and_writes_both_reports(script, tmp_path, monkeypatch, rule):
    trials, real = tmp_path / "t.jsonl", ot.paired_tail
    logged = []
    monkeypatch.setattr(ot, "paired_tail", lambda *a: logged.append(trials.is_file()) or real(*a))
    out = script.main(["--rule", rule, "--fixture", "--data", str(tmp_path), "--out", str(tmp_path / "o"), "--trials",
                       str(trials)])
    rows = [json.loads(x) for x in trials.read_text().splitlines()]
    assert logged and all(logged), "the rows are in the registry before a mark is computed"
    assert len(rows) == 9 and sum(r["n_trials"] for r in rows) == 4
    assert {r["strategy"] for r in rows if r["n_trials"]} == {rule} and all(r["cost_model"] == "v2" for r in rows)
    assert all(("daily_active_sharpe_ann" in r["metrics"]) == bool(r["n_trials"]) for r in rows)
    assert out["judgement"]["outcome"] in ("rejected", "no effect", "not rejected") and out["provisional"]
    s6 = out["gate_v3_sleeve"]["marks"]["s6"]["numbers"]
    assert len(s6["declared"]) == 3 and not s6["undeclared"] and None not in s6["results"].values()
    assert out["gate_v3_sleeve"]["marks"]["s3"]["met"] is None and not out["gate_v3_sleeve"]["can_pass"]
    text = next((tmp_path / "o").glob("*.md")).read_text()
    assert "not a pass" in text and "Diagnostics" in text and "| 2023 |" in text
    assert (out["forecast"] is None) == (rule == "trend_momentum_volcap")


def test_the_script_fills_at_1550_when_there_is_minute_history(script, tmp_path, monkeypatch):
    seen = []

    def arrays(root, data, data_dir, *, end):
        seen.append(end)
        return data.raw_c * 0.999, data.v_last, {"symbols_with_minutes": 1}

    monkeypatch.setattr(script.m1550, "arrays", arrays)
    out = script.main(["--rule", "trend_momentum_volcap", "--fixture", "--data", str(tmp_path), "--out",
                       str(tmp_path / "o"), "--trials", ""])
    assert out["source"]["fill"] == "at_1550" and "15:50" not in out["provisional"] and seen[0] <= "2024-12-31"



def test_the_script_refuses_a_run_on_the_store_without_a_registry(script, tmp_path):
    with pytest.raises(SystemExit, match="fixture only"):
        script.main(["--rule", "trend_momentum_volcap", "--data", str(tmp_path), "--trials", ""])
    assert list(tmp_path.iterdir()) == []
