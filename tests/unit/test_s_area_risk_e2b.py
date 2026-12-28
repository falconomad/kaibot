"""Audit 4 area S, lane engine2b (#1207 S-3, #1208 S-4, #1265 S-7..S-10). Written before the code (CLAUDE.md:
tests first for risk/gate.py and sizing).

Nothing here changes what the pre-registered rule sizes or sends: every new control is OFF unless a builder names it
(no live or research builder does until Product accepts the amendment draft in
docs/prereg/drafts/trend_momentum_amendment_32_draft.md). What changes now is only a label (S-9: a size the per-name
cap decided is labelled `name_cap`, not `vol`) and words.

- S-4: `gate.book_gap_loss`, the BOOK gap scenario (every overnight name falls with the index, beta floored at 1),
  can bind where the per-name scenario cannot: the per-name scenario of a 30-name book at k = 0.1% never passes
  ~9.7%, the book scenario of the same book is ~20% (a crafted book shows the cap binding in the builder too).
- S-8: a participation cap per order (`max_adv_pct` of the name's 20-day average dollar volume), off by default.
- S-9: `atr_floor_pct` (off by default): ATR below that share of the price counts as that share.
"""

import math
from datetime import date

import pytest

from kaibot.risk.gate import BOOK_GAP_BETA_FLOOR, BOOK_GAP_INDEX_PCT, BookLimits, book_gap_loss, gap_loss_ps
from kaibot.risk.portfolio import Instrument, PortfolioBuilder, exposures
from kaibot.strategies.base import TargetList

hyp = pytest.importorskip("hypothesis")
st = hyp.strategies

D = date(2026, 12, 16)
# Hunter as the live rule runs it: k 0.1%, 20% per name, 30 names, 40% sector, gap 15%, cash floor 1%
HUNTER = BookLimits(atr_risk_pct=0.1, max_name_pct=20, max_gross_pct=100, max_overnight_pct=100, max_sector_pct=40,
                    max_names=30, min_cash_pct=1, max_gap_loss_pct=15, run_drawdown_end_pct=27)


def ranked(**kw):
    return PortfolioBuilder(HUNTER, k=0.001, band=0.10, fill="ranked", cash_reserve=0.03, **kw)


def tl(weights, strategy="trend_momentum"):
    return TargetList(strategy, D, weights, sizing="atr_risk", resize=False)


def thirty(px=100.0, atr=1.0, beta=None, adv20=None):
    syms = [f"S{i:02d}" for i in range(30)]
    market = {s: Instrument(px, atr, f"sec{i % 10}", beta=beta, adv20=adv20) for i, s in enumerate(syms)}
    return syms, market


# ------------------------------------------------------------------ S-4: the book gap scenario (pure)
def test_book_gap_constants_are_the_1987_day_and_a_beta_floor_of_one():
    assert BOOK_GAP_INDEX_PCT == 20.5 and BOOK_GAP_BETA_FLOOR == 1.0


def test_book_gap_loss_worked_example():
    # $97,000 overnight at beta 1 (floor): 20.5% of it; a name at beta 1.5 loses 30.75% of its value
    assert book_gap_loss({"A": 97_000.0}, {}) == pytest.approx(19_885.0)
    assert book_gap_loss({"A": 10_000.0}, {"A": 1.5}) == pytest.approx(3_075.0)
    # a beta below the floor, a missing, NaN or negative beta all count as the floor (never "falls less")
    for b in (0.3, None, math.nan, -2.0, math.inf):
        assert book_gap_loss({"A": 10_000.0}, {"A": b}) == pytest.approx(2_050.0)
    # a name never loses more than it is worth
    assert book_gap_loss({"A": 10_000.0}, {"A": 9.0}) == pytest.approx(10_000.0)
    # nothing held, or nothing positive, loses nothing
    assert book_gap_loss({}, {}) == 0.0 and book_gap_loss({"A": 0.0, "B": -5.0}, {}) == 0.0


def test_book_gap_loss_refuses_a_non_finite_value_or_gap():
    with pytest.raises(ValueError):
        book_gap_loss({"A": math.nan}, {})
    with pytest.raises(ValueError):
        book_gap_loss({"A": 1.0}, {}, index_gap_pct=-1.0)
    with pytest.raises(ValueError):
        book_gap_loss({"A": 1.0}, {}, index_gap_pct=math.inf)


@hyp.settings(max_examples=200, deadline=None)
@hyp.given(vals=st.lists(st.floats(0, 1e6), min_size=0, max_size=40),
           betas=st.lists(st.one_of(st.none(), st.floats(-3, 6)), min_size=40, max_size=40),
           g=st.floats(0, 100))
def test_property_book_gap_is_at_least_the_index_gap_and_at_most_the_book(vals, betas, g):
    pos = {f"S{i}": v for i, v in enumerate(vals)}
    beta = {f"S{i}": betas[i] for i in range(len(vals))}
    loss = book_gap_loss(pos, beta, index_gap_pct=g)
    total = sum(vals)
    assert -1e-6 <= loss <= total + 1e-6
    assert loss >= min(g / 100, 1.0) * total - 1e-6 * max(total, 1)


def test_the_per_name_scenario_cannot_bind_for_the_rule_but_the_book_scenario_can():
    """The audit's arithmetic (S-4): 30 names sized at k = 0.1% lose at most 30 x 3 x 0.1% = 9% (ATR term) or
    97% x 10% = 9.7% (floor) in the per-name scenario: never the 15% cap. The book scenario of the same book is
    above 15% whenever the book is more than ~73% invested."""
    syms, market = thirty(px=100.0, atr=1.0)  # 1% ATR: 0.1% / 1% = 10% per name, the cash stops it near 97%
    plan = ranked().build([tl({s: 1.0 for s in syms})], {}, market, equity=100_000, index_up=True, cash=100_000)
    held = {s: plan.targets[("trend_momentum", s)] for s in syms if plan.targets.get(("trend_momentum", s))}
    value = {s: q * market[s].px for s, q in held.items()}
    per_name = sum(q * gap_loss_ps(market[s].px, market[s].atr20) for s, q in held.items())
    assert sum(value.values()) == pytest.approx(97_000, abs=100)
    assert per_name / 100_000 < 0.0975 < HUNTER.max_gap_loss_pct / 100  # cannot bind
    assert plan.guarded == {}
    assert book_gap_loss(value, {}) / 100_000 > 0.19  # ~19.9%: above the 15% cap


# ---------------------------------------------- S-4: the book gap guard in the builder (off by default)
def test_book_gap_guard_is_off_by_default_and_the_plan_is_unchanged():
    syms, market = thirty(beta=1.3)
    base = ranked().build([tl({s: 1.0 for s in syms})], {}, market, equity=100_000, index_up=True, cash=100_000)
    syms2, market2 = thirty()  # no beta at all
    same = ranked().build([tl({s: 1.0 for s in syms2})], {}, market2, equity=100_000, index_up=True, cash=100_000)
    assert base.targets == same.targets and base.guarded == {} and base.binding == same.binding


def test_book_gap_guard_binds_on_a_crafted_book():
    """A cap of 15% on the book scenario: a book of beta-1.3 names may hold at most 15 / (20.5 x 1.3) = 56.3% of
    equity overnight; the last-ranked purchases are cut, worst first, and every cut is labelled `guard:book_gap`."""
    syms, market = thirty(beta=1.3)
    plan = ranked(book_gap_pct=15.0).build([tl({s: 1.0 for s in syms})], {}, market, equity=100_000, index_up=True,
                                           cash=100_000)
    value = {s: q * market[s].px for (_, s), q in plan.targets.items() if q}
    loss = book_gap_loss(value, {s: 1.3 for s in value})
    assert loss <= 15_000 + 1e-6
    assert loss > 15_000 - 0.205 * 1.3 * 100 - 1e-6  # cut by whole shares only: within one share of the cap
    assert sum(value.values()) == pytest.approx(15_000 / (0.205 * 1.3), abs=100)
    assert plan.guarded and set(plan.guarded.values()) == {"book_gap"}
    cut = sorted(plan.guarded)
    untouched = [k for k in plan.sequence if k not in plan.guarded]
    assert max(untouched) < min(cut)  # the worst-ranked purchases are the ones cut
    assert all(plan.binding[k] == "guard:book_gap" for k in cut)


def test_book_gap_guard_never_forces_a_sale():
    syms, market = thirty(beta=2.0)
    held = {("trend_momentum", s): 100 for s in syms[:9]}  # $90,000 at beta 2: 36.9% in the scenario
    plan = ranked(book_gap_pct=15.0).build([tl({s: 1.0 for s in syms})], held, market, equity=100_000,
                                           index_up=True, cash=10_000)
    for k, q in held.items():
        assert plan.targets[k] >= q
    assert all(q >= 0 for q in plan.orders.values())


def test_book_gap_pct_is_validated():
    for bad in (-1.0, math.nan, 0.0, 101.0, True):
        with pytest.raises(ValueError):
            ranked(book_gap_pct=bad)
    with pytest.raises(ValueError):
        PortfolioBuilder(HUNTER, book_gap_pct=15.0)  # the ranked fill only


@hyp.settings(max_examples=60, deadline=None)
@hyp.given(n=st.integers(1, 30), beta=st.floats(0.0, 3.0), cap=st.floats(1.0, 30.0), atr=st.floats(0.5, 5.0))
def test_property_book_gap_guard_holds_the_cap_for_purchases(n, beta, cap, atr):
    syms, market = thirty(atr=atr, beta=beta)
    syms = syms[:n]
    plan = ranked(book_gap_pct=cap).build([tl({s: 1.0 for s in syms})], {}, market, equity=100_000, index_up=True,
                                          cash=100_000)
    value = {s: q * market[s].px for (_, s), q in plan.targets.items() if q}
    assert book_gap_loss(value, {s: beta for s in value}) <= 100_000 * cap / 100 + 1e-6


# ------------------------------------------------------------------ S-8: participation per order (off by default)
def test_participation_cap_cuts_an_order_to_its_share_of_adv():
    # one name, ATR 0.2% of price: wants the 20% name cap = $20,000; ADV $500,000 at 1% allows $5,000 = 50 shares
    market = {"A": Instrument(100.0, 0.2, "x", adv20=500_000.0)}
    off = ranked().build([tl({"A": 1.0})], {}, market, equity=100_000, index_up=True, cash=100_000)
    on = ranked(max_adv_pct=1.0).build([tl({"A": 1.0})], {}, market, equity=100_000, index_up=True, cash=100_000)
    assert off.targets[("trend_momentum", "A")] == 200
    assert on.targets[("trend_momentum", "A")] == 50
    assert on.guarded == {("trend_momentum", "A"): "adv"} and on.binding[("trend_momentum", "A")] == "guard:adv"


def test_participation_cap_counts_the_order_not_the_holding():
    market = {"A": Instrument(100.0, 0.5, "x", adv20=500_000.0)}
    lists = [TargetList("trend_momentum", D, {"A": 1.0}, sizing="atr_risk", resize=True)]
    plan = ranked(max_adv_pct=1.0).build(lists, {("trend_momentum", "A"): 100}, market, equity=100_000,
                                         index_up=True, cash=90_000)
    # wants 200 (k 0.1% / ATR 0.5) -> +100; the cap allows +50 per order
    assert plan.orders == {("trend_momentum", "A"): 50}


def test_participation_cap_fails_closed_without_adv_and_never_cuts_a_sale():
    market = {"A": Instrument(100.0, 1.0, "x"), "B": Instrument(50.0, 1.0, "y", adv20=1e9)}
    plan = ranked(max_adv_pct=1.0).build([tl({"B": 1.0})], {("trend_momentum", "A"): 40}, market, equity=100_000,
                                         index_up=True, cash=96_000)
    assert plan.orders[("trend_momentum", "A")] == -40  # the sale goes out in full
    plan2 = ranked(max_adv_pct=1.0).build([tl({"A": 1.0})], {}, market, equity=100_000, index_up=True,
                                          cash=100_000)
    assert plan2.targets.get(("trend_momentum", "A"), 0) == 0 and plan2.guarded == {("trend_momentum", "A"): "adv"}


def test_participation_cap_never_binds_for_the_research_account():
    """The universe needs ADV >= $50M; at 1% that allows $500,000 per order. The largest order of the rule is the
    per-name cap, 20% of equity: the cap cannot bind below $2.5M of equity, so no research run ($100,000 start)
    and no live pot ($95,000) changes."""
    syms, market = thirty(px=100.0, atr=0.1, adv20=50e6)  # every name wants the full 20% cap
    off = ranked().build([tl({s: 1.0 for s in syms})], {}, market, equity=2_400_000, index_up=True, cash=2_400_000)
    on = ranked(max_adv_pct=1.0).build([tl({s: 1.0 for s in syms})], {}, market, equity=2_400_000, index_up=True,
                                       cash=2_400_000)
    assert on.targets == off.targets and on.guarded == {}


def test_max_adv_pct_is_validated():
    for bad in (0.0, -1.0, math.nan, 101.0, True):
        with pytest.raises(ValueError):
            ranked(max_adv_pct=bad)


# ------------------------------------------------------------------ S-9: the label, and the ATR floor (off by default)
def test_a_near_zero_atr_is_labelled_name_cap_not_vol():
    market = {"A": Instrument(50.0, 0.01, "x")}  # 2 basis points; below 1 it is a fault in the bars (audit A3, D6)
    plan = ranked().build([tl({"A": 1.0})], {}, market, equity=95_000, index_up=True, cash=95_000)
    assert plan.targets[("trend_momentum", "A")] == 380  # 20% of $95,000 at $50: the per-name cap
    assert plan.binding[("trend_momentum", "A")] == "name_cap"


def test_a_volatility_size_below_the_cap_keeps_its_vol_label():
    market = {"A": Instrument(100.0, 2.0, "x")}
    plan = ranked().build([tl({"A": 1.0})], {}, market, equity=100_000, index_up=True, cash=100_000)
    assert plan.targets[("trend_momentum", "A")] == 50 and plan.binding[("trend_momentum", "A")] == "vol"


def test_atr_floor_sizes_a_near_zero_atr_as_the_floor():
    market = {"A": Instrument(50.0, 0.01, "x")}  # 2 basis points; below 1 it is a fault in the bars (audit A3, D6)
    plan = ranked(atr_floor_pct=0.5).build([tl({"A": 1.0})], {}, market, equity=95_000, index_up=True,
                                           cash=95_000)
    # ATR counted as 0.5% of $50 = $0.25: 95,000 x 0.001 / 0.25 = 380 shares... the cap is also 380: use $95,000
    # at a $100 stock instead for a clean case below; here both agree
    assert plan.targets[("trend_momentum", "A")] == 380
    market = {"A": Instrument(100.0, 0.02, "x")}
    plan = ranked(atr_floor_pct=0.5).build([tl({"A": 1.0})], {}, market, equity=95_000, index_up=True,
                                           cash=95_000)
    assert plan.targets[("trend_momentum", "A")] == 190  # 95 / 0.50 = 190 ($19,000 < the $19,000 cap: equal)
    plan = ranked(atr_floor_pct=1.0).build([tl({"A": 1.0})], {}, market, equity=95_000, index_up=True,
                                           cash=95_000)
    assert plan.targets[("trend_momentum", "A")] == 95 and plan.binding[("trend_momentum", "A")] == "vol"


def test_atr_floor_does_not_change_an_ordinary_atr():
    market = {"A": Instrument(100.0, 2.0, "x")}
    a = ranked().build([tl({"A": 1.0})], {}, market, equity=100_000, index_up=True, cash=100_000)
    b = ranked(atr_floor_pct=0.5).build([tl({"A": 1.0})], {}, market, equity=100_000, index_up=True, cash=100_000)
    assert a.targets == b.targets and a.binding == b.binding


def test_atr_floor_pct_is_validated():
    for bad in (0.0, -1.0, math.nan, 11.0, True):
        with pytest.raises(ValueError):
            ranked(atr_floor_pct=bad)


def test_exposures_unchanged_by_the_new_instrument_fields():
    m = {"A": Instrument(100.0, 2.0, "x", beta=1.4, adv20=1e8)}
    assert exposures({("t", "A"): 10}, m).gap_loss == 10 * gap_loss_ps(100.0, 2.0)


# ------------------------------------------------------------------ S-3: the 15%-move lock-out, said honestly
def test_clears_in_counts_the_sessions_until_the_last_big_move_leaves_the_window():
    import numpy as np

    from kaibot.strategies.momentum import MOVE_WINDOW, big_move, clears_in
    flat = np.full((MOVE_WINDOW + 1, 4), 100.0)
    c = flat.copy()
    c[-1, 0] = 80.0  # a -20% move on the last return: 90 sessions to clear
    c[1:, 1] = 120.0  # a +20% move on the oldest return of the window: clears after the next session
    c[45:, 2] = 86.0  # -14%: not a big move
    c[30:, 3], c[60:, 3] = 70.0, 50.0  # two moves: the later one decides
    assert clears_in(c).tolist() == [90, 1, 0, 60]  # the move on return 59 (of 0..89) leaves after 60
    assert (clears_in(c) > 0).tolist() == big_move(c).tolist()


def test_not_buyable_lists_the_entry_band_names_the_rule_skips_with_when_they_clear():
    import numpy as np

    from kaibot.strategies.momentum import MOVE_WINDOW, TrendMomentum

    class View:
        symbols = ["A", "B", "C", "D", "E"]

        def close(self, n):
            c = np.full((n, 5), 100.0)
            c[-1, 0] = 75.0  # A: crashed on the last day
            return c

    sells = {0: "gap", 1: None, 2: "trend", 3: None, 4: "gap"}
    order = np.array([0, 1, 2, 3, 4])
    rule = TrendMomentum()
    out = rule.with_params(enter_top=1.0).not_buyable(View(), order, {"E": 5.0}, sells.get)
    assert out == {"A": {"why": "gap", "clears_in_sessions": MOVE_WINDOW},
                   "C": {"why": "trend", "clears_in_sessions": None}}  # E is held: its sale is in `sell`
    assert rule.not_buyable(View(), order, {}, lambda j: None) == {}
