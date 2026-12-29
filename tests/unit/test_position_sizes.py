"""Custom's sizes and stock lists (addenda/position_sizes.md). Written before any run: every cap holds after the
sizes, whatever they ask for; the defaults are the builder as it was; the replay, side runs and the live path agree."""

from __future__ import annotations

import copy
import math
from dataclasses import replace
from datetime import date

import numpy as np
import pytest
from test_live_daily import I0, I1, POL, Harness, reference, venue_fills, venue_orders
from test_live_daily import data as _data
from test_profile_rules import one, prof
from test_side_runs import Server, _any_time_of_day, custom, evening  # noqa: F401  (the autouse fixture too)
from test_side_runs import fx as _fx

from kaibot.engine import live_daily as ld
from kaibot.engine import profile_rules as pr
from kaibot.engine.daily import decide_after_close, momentum_builder, momentum_limits, run_daily
from kaibot.evaluation import side_runs as sr
from kaibot.risk.gate import BookLimits
from kaibot.risk.portfolio import SCORE_LOW, SCORE_TOP, SIZES, Instrument, PortfolioBuilder, score_weights
from kaibot.strategies import momentum as mom
from kaibot.strategies.base import TargetList

hyp = pytest.importorskip("hypothesis")
st = hyp.strategies
data, fx = _data, _fx
TREND = mom.VERSIONS["trend_momentum"]
D = date(2026, 12, 23)
WIDE = BookLimits(atr_risk_pct=0.1, max_name_pct=20, max_gross_pct=100, max_overnight_pct=100, max_sector_pct=40,
                  max_names=10, min_cash_pct=1, max_gap_loss_pct=15, run_drawdown_end_pct=27)


def ranked(lim=WIDE, **kw):
    return PortfolioBuilder(lim, k=0.001, fill="ranked", cash_reserve=0.03, **kw)


def plan(b, weights, market, held=None, cash=100_000.0, eq=100_000.0, resize=False):
    cur = {("r", s): q for s, q in (held or {}).items()}
    p = b.build([TargetList("r", D, weights, resize=resize)], cur, market, equity=eq, cash=cash)
    return {s: q for (_, s), q in p.targets.items()}, p


def stocks(n, px=10.0, atr=0.2, adv=1e9, sectors=5):
    return {f"S{i}": Instrument(px, atr * (1 + i % 3), f"x{i % sectors}", adv20=adv) for i in range(n)}


# ------------------------------------------------------------------ the sizes


def test_the_same_for_each_is_an_equal_part_of_what_may_be_invested():
    m = stocks(10)
    got, p = plan(ranked(size_by="same"), dict.fromkeys(m, 1.0), m)
    assert set(got.values()) == {970}  # (100% - the 3% reserve) / 10 names of $100,000 at $10, whatever its swings
    assert not p.guarded
    got, _ = plan(ranked(replace(WIDE, min_cash_pct=20), size_by="same"), dict.fromkeys(m, 1.0), m)
    assert set(got.values()) == {800}  # the owner's 20% in cash comes first
    lim = replace(WIDE, max_gross_pct=60, max_overnight_pct=60)
    got, _ = plan(ranked(lim, size_by="same"), dict.fromkeys(m, 1.0), m)
    assert set(got.values()) == {600}


@pytest.mark.parametrize("n", [1, 2, 3, 10, 50])
def test_score_parts_are_bounded_and_average_one(n):
    w = [x * SCORE_TOP for x in score_weights([f"S{i}" for i in range(n)]).values()]
    assert sum(w) == pytest.approx(n) and w == sorted(w, reverse=True)
    assert all(SCORE_LOW - 1e-12 <= x <= SCORE_TOP + 1e-12 for x in w)
    if n > 1:
        assert (w[0], w[-1]) == pytest.approx((SCORE_TOP, SCORE_LOW))


def test_more_of_the_best():
    m = stocks(10)
    got, _ = plan(ranked(size_by="score"), score_weights(list(m)), m)
    q = [got[s] for s in m]
    assert q[0] == 1455 and q[-1] == 485 and q == sorted(q, reverse=True) and sum(q) * 10 <= 97_000


def test_swings_is_the_builder_as_it_was():
    assert ranked() == ranked(size_by="swings")
    with pytest.raises(ValueError):
        ranked(size_by="atr")
    with pytest.raises(ValueError):
        PortfolioBuilder(WIDE, size_by="same")  # the ranked fill only
    s = mom.VERSIONS["trend_momentum"]
    assert momentum_builder(s, POL, 100.0).band == 0.10 and momentum_builder(s, POL, 100.0).max_adv_pct is None


def test_one_buy_is_at_most_its_share_of_the_traded_value():
    m = {**stocks(3), "S1": Instrument(10.0, 0.2, "x1", adv20=200_000.0), "S2": Instrument(10.0, 0.2, "x2")}
    got, p = plan(ranked(size_by="same", max_adv_pct=1.0), dict.fromkeys(m, 1.0), m)
    assert got["S0"] == 970 and got["S1"] == 200  # 1% of $200,000
    assert got["S2"] == 0 and p.guarded[("r", "S2")] == "adv"  # what it trades is not known: no buy
    sold, _ = plan(ranked(max_adv_pct=0.1), {}, m, held={"S1": 5000})
    assert sold["S1"] == 0  # a sale is never cut


cap = st.sampled_from([5.0, 12.0, 20.0, 40.0, 60.0, 100.0])


@hyp.settings(max_examples=250, deadline=None)
@hyp.given(by=st.sampled_from(SIZES), name=cap, gross=cap, sector=cap, names=st.integers(1, 12),
           rows=st.lists(st.tuples(st.floats(5, 900), st.floats(0.002, 0.2), st.integers(0, 3), st.integers(0, 400)),
                         min_size=1, max_size=14),
           most=st.sampled_from([None, 0.1, 5.0]), band=st.sampled_from([0.01, 0.1, 0.5, 0.99]), resize=st.booleans())
def test_no_size_ever_passes_a_cap(by, name, gross, sector, names, rows, most, band, resize):
    """What is bought never takes the book past a limit; a name already above it is not bought further."""
    from kaibot.risk.gate import CUSTOM_PAPER_CEILINGS

    eq = 100_000.0
    lim = replace(WIDE, max_name_pct=name, max_gross_pct=gross, max_overnight_pct=gross, max_sector_pct=sector,
                  max_names=names)
    m = {f"S{i}": Instrument(px, px * a, f"x{s}", adv20=1e6 * (i + 1)) for i, (px, a, s, _) in enumerate(rows)}
    held, left = {}, eq
    for s, (px, _, _, q) in zip(m, rows, strict=True):
        q = min(q, int(left // px))
        if q and len(held) < names:
            held[s] = q
            left -= q * px
    weights = score_weights(list(m)) if by == "score" else dict.fromkeys(m, 1.0)
    b = ranked(lim, size_by=by, max_adv_pct=most, band=band, ceilings=CUSTOM_PAPER_CEILINGS)
    got, _ = plan(b, weights, m, held=held, cash=left, eq=eq, resize=resize)
    value = {s: q * m[s].px for s, q in got.items()}
    grown = [s for s, q in got.items() if q > held.get(s, 0)]
    tol = 1e-6 * eq
    for s in grown:
        assert value[s] <= name / 100 * eq + tol
        assert sum(v for x, v in value.items() if m[x].sector == m[s].sector) <= sector / 100 * eq + tol
        assert most is None or (got[s] - held.get(s, 0)) * m[s].px <= most / 100 * m[s].adv20 + tol
    if grown:
        assert sum(value.values()) <= min(gross, 97) / 100 * eq + tol
    spent = sum((got[s] - held.get(s, 0)) * m[s].px for s in got)
    assert not grown or left - spent >= 0.03 * eq - tol
    assert sum(q > 0 for q in got.values()) <= max(names, len(held))


# ------------------------------------------------------------------ back in line


def test_resize_waits_until_the_holding_is_off_by_that_much():
    m = stocks(3)
    b = ranked(size_by="same", band=0.25)
    keep = {"S0": 1250, "S1": 1163, "S2": 600}  # full size 970: 29% and 20% above, 38% below
    got, _ = plan(b, dict.fromkeys(m, 1.0), m, held=keep, resize=True, cash=70_000)
    assert got == {"S0": 970, "S1": 1163, "S2": 970}


def test_the_rule_resizes_at_every_decision_only_when_it_is_set(data):
    ks = [k for k in range(I0, I1) if TREND.decision_day(data.day(k), data.day(k + 1))]
    flags = {off: {decide_after_close(replace(TREND, resize_off=off), data, k, data.day(k + 1), {}).resize for k in ks}
             for off in (None, 0.2)}
    assert flags == {None: {True, False}, 0.2: {True}}
    band = lambda **kw: ld.live_builder(replace(TREND, **kw), momentum_limits(TREND, POL, 100.0)).band  # noqa: E731
    assert (band(), band(resize_off=0.25), band(resize_off=1.0)) == (0.10, 0.25, pytest.approx(1.0))
    assert band(resize_off=0.25, market_action="hold_half") == 0.10  # else half would not be reached


# ------------------------------------------------------------------ one decision core


SETS = {"same": {"size_by": "same"}, "score": {"size_by": "score", "max_names": 12},
        "all": {"size_by": "score", "resize_off": 0.05, "max_traded": 0.1, "max_names": 8}}


@pytest.mark.parametrize("which", SETS)
def test_the_live_path_and_the_replay_size_alike(data, tmp_path, which):
    s = replace(TREND, **SETS[which])
    b = ld.live_builder(s, momentum_limits(s, POL, 100.0))
    assert b == momentum_builder(s, POL, 100.0)
    ref = reference(data, s, b)
    h = Harness(data, s, b, tmp_path)
    h.run()
    assert venue_orders(h.broker) == venue_orders(ref.broker) and venue_fills(h.broker) == venue_fills(ref.broker)
    assert venue_fills(ref.broker) != venue_fills(reference(data, TREND, None).broker) and len(ref.fills) > 20


def test_a_side_run_sizes_as_the_replay_on_the_owners_list(fx, monkeypatch):
    d, i0 = fx
    monkeypatch.setattr(sr, "MAX_SESSIONS", 60)
    mine = [d.symbols[j] for j in np.flatnonzero(d.ok[i0])][:12]
    srv = Server(custom(d, i0, size_by="score", resize_off_pct=5, max_traded_pct=2, enter_top_pct=50, exit_top_pct=60,
                        max_names=5, universe="list", universe_list_id=3, universe_symbols=mine))
    for i in range(i0 + 5, i0 + 41, 5):
        evening(srv, d, i)
    rule, pol, p = sr.rule_for(srv.runs[1], srv.runs[1]["versions"][0], False)
    ref = run_daily(rule.strategy, pr.profile_view(p, d), pol, i0, i0 + 40, equity0=25_000.0, builder=rule.builder,
                    keep_open=True)
    fills = [(x["symbol"], x["side"], x["qty"]) for day in srv.days[1] for x in day["ledger"] if x["kind"] == "fill"]
    assert fills and fills == [(f["symbol"], f["side"], f["qty"]) for f in ref.fills]
    assert {f[0] for f in fills} <= set(mine)


# ------------------------------------------------------------------ the profile's settings and stocks


def test_the_settings_reach_the_rule_and_its_builder():
    r = one({"size_by": "score", "resize_off_pct": 25, "max_traded_pct": 0.5})
    assert (r.strategy.size_by, r.strategy.resize_off, r.strategy.max_traded) == ("score", 0.25, 0.5)
    assert (r.builder.size_by, r.builder.band, r.builder.max_adv_pct) == ("score", 0.25, 0.5)
    r = one({"size_by": "swings", "resize_off_pct": None, "max_traded_pct": None})
    assert r.strategy == one().strategy and replace(r.builder, ceilings=None) == one().builder  # what they start with


def test_the_view_keeps_only_the_stocks_of_the_list(data):
    ok = [data.symbols[j] for j in np.flatnonzero(data.ok[-1])]
    want = {"universe": "list", "universe_list_id": 3, "universe_symbols": [*ok[:6], "ZZZZ"],
            "universe_exclude": [ok[0]]}
    v = pr.profile_view(prof(want), data)
    assert {v.symbols[j] for j in np.flatnonzero(v.ok[-1])} == set(ok[1:6])
    assert (v.ok <= data.ok).all()  # never a stock the index of that day, or a screen, had left out
    picked = pr.profile_view(prof({**want, "universe": "picked"}), data)
    assert np.array_equal(picked.ok, v.ok)
    assert pr.profile_view(prof({"universe_symbols": ok[:6]}), data) is data  # kept, unused, with another choice
    d = copy.copy(data)
    d.notes = {"key_of": {"NEW": ok[1]}}  # past prices keep a stock under its store key
    v = pr.profile_view(prof({"universe": "picked", "universe_symbols": ["NEW", *ok[2:6]]}), d)
    assert {v.symbols[j] for j in np.flatnonzero(v.ok[-1])} == set(ok[1:6])


def test_todays_tickers_find_their_past_prices():
    from types import SimpleNamespace

    from kaibot.evaluation.profile_trials import keys_of
    from kaibot.evaluation.rule_tests import ROOT

    s = ["BK", "APP@2026-11-05", "SPY", "AAPL"]
    d = SimpleNamespace(symbols=s, _col=dict.fromkeys(s), dates=np.array(["2024-12-31"], dtype="datetime64[D]"))
    assert keys_of(d, ROOT) == {"BNY": "BK", "APP": "APP@2026-11-05"}


def test_a_stock_taken_off_the_list_is_sold_at_the_next_decision(data):
    k = next(k for k in range(I0, I1) if TREND.decision_day(data.day(k), data.day(k + 1)))
    tl = decide_after_close(TREND, data, k, data.day(k + 1), {})
    held = tl.features["buy"][0]
    ok = [data.symbols[j] for j in np.flatnonzero(data.ok[k]) if data.symbols[j] != held][:10]
    v = pr.profile_view(prof({"universe": "picked", "universe_symbols": ok}), ld.as_of(data, k))
    assert decide_after_close(TREND, v, k, data.day(k + 1), {held: 5.0}).features["sell"] == {held: "rank"}


def test_a_stock_without_a_known_range_is_not_sized():
    """No ATR, no size: also with equal parts (the gap scenario needs it)."""
    got, _ = plan(ranked(size_by="same"), {"A": 1.0}, {"A": Instrument(10.0, math.nan, "x")})
    assert got.get("A", 0) == 0
