"""#546 (weekly mutation testing), target `sizing` (risk/portfolio.py): tests for the survivors of run 47654169044
(6 Dec 2026). Each test names what it pins down; together they kill the survivors of `_fits`, `_guards`, `_qty`,
`_ok`, `_own_sector`, `exposures`, `Exposure.snapshot_fields` and `PortfolioBuilder.__post_init__`.

The builder's private checks are called directly: `_fits` (the no-trade band's re-check) and `_guards` (the ranked
fill's outer guards) only act in books the ordinary sizing seldom builds, so a whole `build` rarely reaches them."""

import math
from datetime import date
from types import SimpleNamespace

import pytest

from kaibot.risk.gate import BookLimits
from kaibot.risk.portfolio import Exposure, Instrument, PortfolioBuilder, Skip, _ok, _own_sector, _qty, exposures
from kaibot.strategies.base import TargetList

EQ = 100_000.0
LIM = BookLimits(atr_risk_pct=0.1, max_name_pct=15, max_gross_pct=100, max_overnight_pct=100, max_sector_pct=30,
                 max_names=20, min_cash_pct=2, max_gap_loss_pct=12)


def mk(px=100.0, atr=2.0, sector="tech"):
    return Instrument(px=px, atr20=atr, sector=sector)


def fits(book, market, *, lim=LIM, budgets=None, active=(), other=0.0, eq=EQ):
    pb = PortfolioBuilder(lim)
    px = {s: market[s].px for (_, s) in book}
    return pb._fits(dict(book), market, px, eq, budgets, set(active), other)


# ------------------------------------------------------------------ small helpers
def test_ok_is_a_finite_positive_number_only():
    assert _ok(1) and _ok(0.5)
    assert not _ok(0) and not _ok(0.0)  # zero is not a usable price or ATR
    assert not _ok(-1.0) and not _ok(-5)  # a negative number is finite, and still not usable
    assert not _ok(math.inf) and not _ok(math.nan) and not _ok(True) and not _ok("3")


def test_qty_reads_a_ledger_sleeve_by_its_qty():
    assert _qty(SimpleNamespace(qty=3.0)) == 3
    assert _qty(SimpleNamespace(qty=2.9999999999)) == 3  # a float a hair under a whole share
    assert _qty(4.7) == 4 and _qty(-2) == 0


def test_a_symbol_not_in_the_market_is_its_own_sector():
    assert _own_sector({}, "ZZZ") == "own:ZZZ"
    assert _own_sector({"A": mk(sector=None)}, "A") == "own:A"
    assert _own_sector({"A": mk(sector="energy")}, "A") == "energy"


# ------------------------------------------------------------------ exposures
def test_exposures_without_other_exposure_count_the_book_alone():
    ex = exposures({("m", "A"): 10}, {"A": mk()})
    assert ex.gross == ex.overnight == 1_000.0


def test_exposures_skip_an_empty_position_and_go_on():
    # ("m", "A") sorts first and holds nothing; its symbol has no price (a sold name): skipped, not an error, and
    # the next position is still counted
    ex = exposures({("m", "A"): 0, ("m", "B"): 1}, {"B": mk()})
    assert ex.overnight == 100.0 and ex.sectors == {"tech": 100.0}


def test_exposures_count_a_one_share_position():
    ex = exposures({("m", "A"): 1}, {"A": mk()})
    assert ex.overnight == 100.0 and ex.gap_loss == 10.0


def test_exposures_add_up_a_sector_and_ignore_an_unusable_atr():
    ex = exposures({("m", "A"): 10, ("m", "B"): 20, ("n", "C"): 5},
                   {"A": mk(), "B": mk(), "C": mk(atr=math.inf, sector="energy")})
    assert ex.sectors == {"tech": 3_000.0, "energy": 500.0}
    # A and B: 10% of $100 (3 ATR = $6 is less); C has no usable ATR: the 10% floor, never an infinite loss
    assert ex.gap_loss == 30 * 10.0 + 5 * 10.0


def test_snapshot_fields_of_an_empty_sector_read_zero():
    ex = Exposure(gross=1.0, overnight=1.0, sectors={"tech": 1.0}, gap_loss=0.1)
    f = ex.snapshot_fields("E", {"E": mk(sector="energy")})
    assert f["sector_exposure"] == 0.0 and isinstance(f["sector_exposure"], float)


# ------------------------------------------------------------------ __post_init__
def test_k_must_be_positive_and_finite():
    for k in (0, 0.0, -1.0, math.inf, math.nan):
        with pytest.raises(ValueError, match="k must be > 0"):
            PortfolioBuilder(LIM, k=k)


def test_band_is_in_zero_inclusive_to_one_exclusive():
    assert PortfolioBuilder(LIM, band=0.0).band == 0.0
    for band in (1.0, 1.5, -0.1):
        with pytest.raises(ValueError, match=r"band in \[0, 1\)"):
            PortfolioBuilder(LIM, band=band)


def test_the_builders_errors_say_what_is_wrong():
    with pytest.raises(ValueError, match="^fill is pro_rata or ranked$"):
        PortfolioBuilder(LIM, fill="even")
    with pytest.raises(ValueError, match=r"^cash_reserve is for the ranked fill, in \[0, 1\)$"):
        PortfolioBuilder(LIM, cash_reserve=0.1)
    with pytest.raises(ValueError, match="^the index mode is for the ranked fill$"):
        PortfolioBuilder(LIM, index_symbol="SPY")


def test_cash_reserve_is_in_zero_inclusive_to_one_exclusive():
    assert PortfolioBuilder(LIM, fill="ranked", cash_reserve=0.0).cash_reserve == 0.0
    with pytest.raises(ValueError, match="cash_reserve"):
        PortfolioBuilder(LIM, fill="ranked", cash_reserve=1.0)


def test_sleeve_budget_is_for_the_index_mode_in_zero_to_a_hundred():
    with pytest.raises(ValueError, match="sleeve_budget_pct"):
        PortfolioBuilder(LIM, fill="ranked", sleeve_budget_pct=50)  # no index
    for pct in (0, 0.5, 100):
        assert PortfolioBuilder(LIM, fill="ranked", index_symbol="SPY", sleeve_budget_pct=pct).sleeve_budget_pct == pct
    with pytest.raises(ValueError, match="sleeve_budget_pct"):
        PortfolioBuilder(LIM, fill="ranked", index_symbol="SPY", sleeve_budget_pct=100.5)


def test_a_research_index_ceiling_lifts_the_index_cap_ceiling():
    lim = BookLimits(atr_risk_pct=0.1, max_name_pct=15, max_sector_pct=30, max_index_pct=40)
    pb = PortfolioBuilder(lim, fill="ranked", index_symbol="SPY", index_ceiling_pct=50)
    assert pb.limits.max_index_pct == 40
    with pytest.raises(ValueError):  # without the research ceiling, 40% loosens the hard ceiling
        PortfolioBuilder(lim, fill="ranked", index_symbol="SPY")


# ------------------------------------------------------------------ _fits: each cap at its edge
def test_fits_gross_at_the_edge_with_the_cash_buffer_and_intraday():
    market = {f"N{i}": mk(sector=f"s{i // 2}") for i in range(7)}
    book = {("m", s): 140 for s in market}  # 7 x $14,000 = $98,000: 100% gross less the 2% cash buffer
    assert fits(book, market)
    assert not fits({**book, ("m", "N6"): 141}, market)  # $100 over
    small = {**book, ("m", "N6"): 130}  # $97,000 + $1,000 intraday = the edge again
    assert fits(small, market, other=1_000.0)
    assert not fits(small, market, other=1_100.0)


def test_fits_overnight_at_the_edge():
    lim = BookLimits(atr_risk_pct=0.1, max_name_pct=15, max_overnight_pct=50, max_sector_pct=30)
    market = {f"N{i}": mk(sector=f"s{i}") for i in range(4)}
    book = {("m", s): 125 for s in market}  # $50,000
    assert fits(book, market, lim=lim)
    assert not fits({**book, ("m", "N3"): 126}, market, lim=lim)


def test_fits_sector_at_the_edge():
    market = {f"T{i}": mk(sector="tech") for i in range(3)}
    book = {("m", s): 100 for s in market}  # $30,000 in one sector, 30% allowed
    assert fits(book, market)
    assert not fits({**book, ("m", "T2"): 101}, market)


def test_fits_gap_loss_at_the_edge():
    market = {f"N{i}": mk(atr=5.0, sector=f"s{i}") for i in range(8)}  # 3 ATR = $15 a share
    book = {("m", s): 100 for s in market}  # 800 shares x $15 = $12,000, 12% allowed
    assert fits(book, market)
    assert not fits({**book, ("m", "N7"): 101}, market)


def test_fits_name_cap_adds_the_sleeves_of_one_symbol():
    market = {"A": mk()}
    assert fits({("a", "A"): 75, ("b", "A"): 75}, market)  # $15,000 together, 15% allowed
    assert not fits({("a", "A"): 75, ("b", "A"): 76}, market)


def test_fits_budget_of_an_active_strategy_only():
    market = {"A": mk(sector="x"), "B": mk(sector="y"), "C": mk(sector="z")}
    book = {("a", "A"): 100, ("a", "B"): 100, ("b", "C"): 50}
    budgets = {"a": 20, "b": 1}  # a: $20,000 exactly; b (not active) holds 5% against a 1% budget
    assert fits(book, market, budgets=budgets, active={"a"})
    assert not fits({**book, ("a", "B"): 101}, market, budgets=budgets, active={"a"})
    assert not fits(book, market, budgets=budgets, active={"a", "b"})


def test_fits_forgives_a_rounding_error_of_the_sum():
    # 50,000 x $0.30000000000000004 = $15,000.000000000002: the name cap's $15,000 by a rounding error only
    market = {"A": mk(px=0.1 * 3, atr=0.01)}
    assert fits({("a", "A"): 50_000}, market)


# ------------------------------------------------------------------ _guards: the ranked fill's outer guards
GLIM = BookLimits(atr_risk_pct=0.1, max_name_pct=15, max_gross_pct=100, max_overnight_pct=100, max_sector_pct=30,
                  max_names=20, min_cash_pct=2, max_gap_loss_pct=12, max_index_pct=20)
GPB = PortfolioBuilder(GLIM, fill="ranked", index_symbol="SPY")


def guards(tgt, market, *, cur=None, fixed=None, budgets=None, active=(), other=0.0, pb=GPB, eq=EQ):
    tgt = dict(tgt)
    seq = list(tgt)
    px = {s: market[s].px for (_, s) in {**(fixed or {}), **tgt}}
    g = pb._guards(tgt, dict(cur or {}), dict(fixed or {}), seq, market, px, eq, budgets, set(active), other)
    return tgt, g


def test_guard_gross_takes_intraday_exposure_off_the_room():
    market = {f"N{i}": mk() for i in range(7)}
    market["N0"] = mk(atr=math.inf)  # no usable ATR: the gap guard takes the 10% floor, never an infinite loss
    tgt, g = guards({("m", s): 140 for s in market}, market, other=1_000.0)  # $98,000 + $1,000 intraday
    assert tgt[("m", "N6")] == 130 and g == {("m", "N6"): "gross"}


def test_guard_overnight_cuts_the_last_purchase_never_below_its_position_then_the_one_before():
    lim = BookLimits(atr_risk_pct=0.1, max_name_pct=15, max_overnight_pct=50, max_sector_pct=30)
    pb = PortfolioBuilder(lim, fill="ranked")
    market = {f"N{i}": mk() for i in range(5)}
    want = {("m", "N0"): 125, ("m", "N1"): 125, ("m", "N2"): 125, ("m", "N3"): 125, ("m", "N4"): 50}  # $55,000
    tgt, g = guards(want, market, cur={("m", "N4"): 20}, pb=pb)
    assert tgt[("m", "N4")] == 20 and tgt[("m", "N3")] == 105  # $5,000 over: 30 shares, then the 20 left
    assert g == {("m", "N4"): "overnight", ("m", "N3"): "overnight"}


def test_guard_gap_uses_the_atr():
    market = {f"N{i}": mk(atr=5.0) for i in range(9)}  # 3 ATR = $15 a share, above the 10% floor
    tgt, g = guards({("m", s): 100 for s in market}, market)  # $13,500 of gap loss, 12% = $12,000 allowed
    assert tgt[("m", "N8")] == 0 and g == {("m", "N8"): "gap"}


def test_guard_name_cap_counts_every_sleeve_of_the_symbol_even_one_share():
    market = {"X": mk()}
    tgt, g = guards({("a", "X"): 1, ("b", "X"): 150}, market)  # $15,100, 15% = $15,000
    assert tgt == {("a", "X"): 1, ("b", "X"): 149} and g == {("b", "X"): "name_cap"}


def test_guard_name_cap_on_two_sleeves():
    market = {"X": mk()}
    tgt, g = guards({("a", "X"): 100, ("b", "X"): 100}, market)
    assert tgt == {("a", "X"): 100, ("b", "X"): 50} and g == {("b", "X"): "name_cap"}


def test_guard_index_cap_replaces_the_name_cap_for_the_index():
    market = {"SPY": mk(px=500.0, atr=5.0)}
    tgt, g = guards({("core", "SPY"): 50}, market)  # $25,000 of the index, 20% = $20,000 (name cap not applied)
    assert tgt == {("core", "SPY"): 40} and g == {("core", "SPY"): "index_cap"}


def test_guard_budget_of_an_active_strategy_cuts_its_own_purchase_only():
    market = {f"N{i}": mk() for i in range(5)}
    want = {("a", "N0"): 100, ("a", "N1"): 100, ("a", "N2"): 100, ("a", "N3"): 100, ("b", "N4"): 100}
    tgt, g = guards(want, market, budgets={"a": 30, "b": 50, "c": 1}, active={"a", "b"})
    assert tgt[("a", "N3")] == 0 and tgt[("b", "N4")] == 100 and g == {("a", "N3"): "budget"}
    tgt, g = guards(want, market, budgets={"a": 30, "b": 5}, active={"a"})  # b is not active: its budget is not read
    assert g == {("a", "N3"): "budget"}


def test_guard_skips_a_held_position_and_cuts_the_purchase_before_it():
    market = {"X": mk(), "Y": mk(px=10.0, atr=0.2)}
    want = {("a", "X"): 151, ("a", "Y"): 1}  # X $15,100 (name cap $15,000); Y: one share bought last
    tgt, g = guards(want, market)
    assert tgt == {("a", "X"): 150, ("a", "Y"): 1} and g == {("a", "X"): "name_cap"}
    want = {("a", "X"): 151, ("a", "Y"): 5}  # Y held at 5: no growth, no cut, not marked
    tgt, g = guards(want, market, cur={("a", "Y"): 5})
    assert tgt == {("a", "X"): 150, ("a", "Y"): 5} and g == {("a", "X"): "name_cap"}


def test_guard_ignores_a_rounding_error_of_the_sum():
    market = {"A": mk(px=0.1 * 3, atr=0.01)}  # 50,000 x $0.30000000000000004 = $15,000.000000000002
    tgt, g = guards({("a", "A"): 50_000}, market)
    assert tgt == {("a", "A"): 50_000} and g == {}


def test_guard_cuts_an_excess_of_exactly_the_tolerance_no_further():
    # equity $1e9: the tolerance is $1 exactly. The name cap $150,000,000 is passed by $1: not cut
    market = {"A": mk(px=1.0, atr=0.01)}
    tgt, g = guards({("a", "A"): 150_000_001}, market, eq=1e9)
    assert tgt == {("a", "A"): 150_000_001} and g == {}


# ------------------------------------------------------------------ build (the pro-rata fill): whole plans
# Each scenario below states every field of the plan: the sizes, the orders and their sequence, what bound each
# position, every skip with its detail, and the book's exposure. Worked by hand in the comments.
D = date(2026, 11, 12)


def lim(**kw):
    base = dict(atr_risk_pct=0.1, max_name_pct=15, max_gross_pct=100, max_overnight_pct=100, max_sector_pct=30,
                max_names=20, min_cash_pct=2, max_gap_loss_pct=12)
    return BookLimits(**{**base, **kw})


def inst(px=100.0, atr=2.0, sector="x", **kw):
    return Instrument(px=px, atr20=atr, sector=sector, **kw)


def plan_of(p):
    return {"targets": p.targets, "orders": p.orders, "sequence": p.sequence, "binding": p.binding,
            "skipped": p.skipped, "exposure": p.exposure}


def test_build_no_data_hold_refused_exit_and_unusable_weights():
    market = {"B": inst(px=50.0, atr=math.nan, sector="s1"), "C": inst(sector="s2"),
              "D": inst(sector="s3", can_open=False), "E": inst(sector="s4"), "F": inst(sector="s5"),
              "G": inst(sector="s6"), "H": inst(sector="s7"), "K": inst(sector="s8")}
    cur = {("m", "B"): 10, ("m", "C"): 30, ("m", "E"): 7, ("m", "F"): 0, ("o", "K"): 20}
    t = TargetList("m", D, {"A": 1.0, "B": 1.0, "C": 1.0, "D": 1.0, "E": 0.0, "G": "0.5", "H": math.nan, "F": 0.4},
                   resize=False)
    p = PortfolioBuilder(lim()).build([t], cur, market, equity=100_000, other_exposure=500.0)
    # A: no market data; B: held, no usable ATR (kept, counted); C: held and not resized ("hold"); D: may not open;
    # E: weight 0, held: sold; G, H: a weight that is not a finite number is 0; F: 100,000 x 0.1% x 0.4 / $2 = 20
    # shares; K: another rule's, counted in the exposure only
    assert plan_of(p) == {
        "targets": {("m", "B"): 10, ("m", "C"): 30, ("m", "E"): 0, ("m", "F"): 20},
        "orders": {("m", "E"): -7, ("m", "F"): 20},
        "sequence": [("m", "E"), ("m", "F")],
        "binding": {("m", "C"): "hold", ("m", "E"): "exit", ("m", "F"): "vol"},
        "skipped": [Skip("m", "A", "no_data", "price or ATR(20) missing"),
                    Skip("m", "B", "no_data", "price or ATR(20) missing"),
                    Skip("m", "D", "refused", "no new position in this name now")],
        # B $500 (10% gap floor: no ATR), C $3,000, F $2,000, K $2,000; gross adds the $500 intraday
        "exposure": Exposure(gross=8_000.0, overnight=7_500.0,
                             sectors={"s1": 500.0, "s2": 3_000.0, "s5": 2_000.0, "s8": 2_000.0}, gap_loss=750.0)}


def test_build_trend_filter_and_max_names_rank():
    market = {"A": inst(sector="a"), "B": inst(sector="b"), "C": inst(sector="c"), "E": inst(atr=4.0, sector="e"),
              "F": inst(sector="f")}
    t = TargetList("t", D, {"A": 1.0, "B": 1.0}, index_filter=True)  # the index trend unknown: no rule of t grows
    n = TargetList("n", D, {"C": 0.5, "E": 1.0, "F": 0.5})
    p = PortfolioBuilder(lim(max_names=3)).build([n, t], {("t", "A"): 10, ("n", "F"): 1}, market, equity=100_000)
    # 3 names: the held A and F (one share is held) first, then E (weight 1) before C (weight 0.5)
    assert plan_of(p) == {
        "targets": {("n", "C"): 0, ("n", "E"): 25, ("n", "F"): 25, ("t", "A"): 10, ("t", "B"): 0},
        "orders": {("n", "E"): 25, ("n", "F"): 24},
        "sequence": [("n", "E"), ("n", "F")],
        "binding": {("n", "C"): "max_names", ("n", "E"): "vol", ("n", "F"): "vol", ("t", "A"): "trend",
                    ("t", "B"): "trend"},
        "skipped": [Skip("n", "C", "max_names", ""), Skip("t", "B", "trend", "")],
        "exposure": Exposure(gross=6_000.0, overnight=6_000.0, sectors={"e": 2_500.0, "f": 2_500.0, "a": 1_000.0},
                             gap_loss=650.0)}


def test_build_name_cap_across_sleeves_with_budgets():
    market = {"A": inst(atr=0.5, sector="a"), "B": inst(atr=1.0, sector="b"), "C": inst(sector="c")}
    a = TargetList("a", D, {"A": 1.0, "B": 1.0}, resize=False)
    b = TargetList("b", D, {"A": 1.0, "C": 1.0})
    p = PortfolioBuilder(lim()).build([a, b], {("a", "B"): 60}, market, equity=100_000,
                                      budgets={"a": 20, "b": 50, "z": 1})
    # A: $20,000 wanted by each sleeve, $15,000 for the symbol: 75 + 75. a's budget $20,000 holds B ($6,000, kept)
    # and A ($7,500)
    assert plan_of(p) == {
        "targets": {("a", "A"): 75, ("a", "B"): 60, ("b", "A"): 75, ("b", "C"): 50},
        "orders": {("a", "A"): 75, ("b", "A"): 75, ("b", "C"): 50},
        "sequence": [("a", "A"), ("b", "A"), ("b", "C")],
        "binding": {("a", "A"): "name_cap", ("a", "B"): "hold", ("b", "A"): "name_cap", ("b", "C"): "vol"},
        "skipped": [],
        "exposure": Exposure(gross=26_000.0, overnight=26_000.0, sectors={"a": 15_000.0, "b": 6_000.0, "c": 5_000.0},
                             gap_loss=2_600.0)}


def test_build_budget_counts_the_rules_kept_positions():
    market = {"A": inst(sector="a"), "B": inst(sector="b"), "C": inst(sector="c")}
    a = TargetList("a", D, {"A": 1.0, "B": 1.0, "C": 1.0}, resize=False)
    # a's budget $10,000: B is kept at $6,000 (not resized), so A and C share $4,000 (each wants $5,000)
    p = PortfolioBuilder(lim()).build([a], {("a", "B"): 60, ("o", "C"): 10}, market, equity=100_000,
                                      budgets={"a": 10, "o": 1})
    assert p.targets == {("a", "A"): 20, ("a", "B"): 60, ("a", "C"): 20}
    assert p.binding == {("a", "A"): "budget", ("a", "B"): "hold", ("a", "C"): "budget"}


def test_build_sector_cap_then_gross_when_its_room_equals_the_overnight_room():
    market = {f"T{i}": inst(atr=1.0, sector="tech") for i in range(4)}
    market.update({f"U{i}": inst(atr=1.0, sector=f"u{i}") for i in range(10)})
    s = TargetList("s", D, dict.fromkeys(market, 1.0))
    p = PortfolioBuilder(lim(max_overnight_pct=98)).build([s], {("o", "T0"): 50}, market, equity=100_000)
    # each name wants $10,000. tech: $30,000 less another rule's $5,000 = $25,000 for four. Then gross and overnight
    # leave the same $93,000 (98% less the $5,000 held): named "gross"
    assert p.targets == {**{("s", f"T{i}"): 46 for i in range(4)}, **{("s", f"U{i}"): 74 for i in range(10)}}
    assert set(p.binding.values()) == {"gross"}
    assert p.exposure.sectors["tech"] == 23_400.0  # the other rule's 50 shares of T0 are in `current` only


def test_build_gap_cut_and_an_unaffordable_name():
    market = {f"G{i}": inst(atr=10.0, sector=f"g{i}") for i in range(6)}
    market["X"] = inst(px=5_000.0, atr=500.0, sector="xx")
    g = TargetList("g", D, dict.fromkeys(market, 1.0))
    p = PortfolioBuilder(lim(max_gap_loss_pct=1)).build([g], {}, market, equity=100_000)
    # $1,000 each wanted; the gap loss is 30% of every dollar ($2,100) against $1,000 allowed: each gets $476.19
    assert plan_of(p) == {
        "targets": {**{("g", f"G{i}"): 4 for i in range(6)}, ("g", "X"): 0},
        "orders": {("g", f"G{i}"): 4 for i in range(6)},
        "sequence": [("g", f"G{i}") for i in range(6)],
        "binding": {**{("g", f"G{i}"): "gap" for i in range(6)}, ("g", "X"): "unaffordable"},
        "skipped": [Skip("g", "X", "unaffordable", "one share $5000.00 > room $476.19")],
        "exposure": Exposure(gross=2_400.0, overnight=2_400.0, sectors={f"g{i}": 400.0 for i in range(6)},
                             gap_loss=720.0)}


def test_build_band_keeps_positions_within_ten_percent():
    market = {"A": inst(sector="a"), "B": inst(sector="b")}
    h = TargetList("h", D, {"A": 1.0, "B": 1.0})  # 50 shares each wanted
    p = PortfolioBuilder(lim()).build([h], {("h", "A"): 46, ("h", "B"): 54}, market, equity=100_000)
    assert p.targets == {("h", "A"): 46, ("h", "B"): 54} and p.orders == {} and p.sequence == []
    assert p.binding == {("h", "A"): "band", ("h", "B"): "band"}


def test_build_band_gives_way_when_the_kept_book_breaks_a_cap():
    market = {"A": inst(sector="a"), "B": inst(sector="b")}
    h = TargetList("h", D, {"A": 1.0, "B": 1.0})
    p = PortfolioBuilder(lim(max_name_pct=5)).build([h], {("h", "A"): 46, ("h", "B"): 54}, market, equity=100_000)
    # B kept at 54 ($5,400) breaks the 5% name cap: back to its 50; A kept at 46 only helps
    assert p.targets == {("h", "A"): 46, ("h", "B"): 50} and p.orders == {("h", "B"): -4}
    assert p.binding == {("h", "A"): "band", ("h", "B"): "vol"} and p.sequence == [("h", "B")]


def test_build_band_re_check_reads_the_budgets():
    market = {"A": inst(sector="a"), "B": inst(sector="b")}
    h = TargetList("h", D, {"A": 1.0, "B": 1.0})
    # budget $10,000: 50 + 50 wanted; A kept at 54 would make $10,400: back to 50
    p = PortfolioBuilder(lim()).build([h], {("h", "A"): 54}, market, equity=100_000, budgets={"h": 10})
    assert p.targets == {("h", "A"): 50, ("h", "B"): 50}


def test_a_rule_sending_two_lists_is_refused():
    with pytest.raises(ValueError, match="^a strategy sent its target list twice$"):
        PortfolioBuilder(lim()).build([TargetList("a", D, {}), TargetList("a", D, {})], {}, {}, equity=100_000)


# ------------------------------------------------------------------ _ranked (the pre-registered fill): whole plans
def ranked(lim_, **kw):
    return PortfolioBuilder(lim_, fill="ranked", **kw)


def test_ranked_resizes_bands_sectors_and_skips():
    market = {"H1": inst(sector="h1"), "H2": inst(sector="h2"), "H3": inst(atr=math.nan, sector="h3"),
              "H4": inst(sector="h4"), "X": inst(sector="xx"), "Y": inst(sector="y"), "S": inst(atr=0.5, sector="s"),
              "N1": inst(atr=4.0, sector="n1"), "N2": inst(px=50.0, atr=500.0, sector="n2"),
              "N4": inst(atr=1.0, sector="h4"), "N7": inst(sector="h4"), "N5": inst(atr=0.5, sector="n5"),
              "N6": inst(sector="n6"), "N8": inst(sector="n8")}
    cur = {("a", "H1"): 80, ("a", "H2"): 48, ("a", "H3"): 10, ("a", "H4"): 20, ("a", "X"): 5, ("o", "Y"): 30,
           ("o", "S"): 50}
    a = TargetList("a", D, {"H1": 1.0, "H2": 1.0, "H3": 1.0, "H4": 1.0, "S": 2.0, "N1": 1.0, "N2": 1.0, "N3": 1.0,
                            "N4": 1.0, "N7": 1.0, "Q": "0.5", "R": math.nan, "Z": -1.0, "N5": 1.0, "N6": 1.0,
                            "N8": 1.0})
    p = ranked(lim(max_sector_pct=10, max_gross_pct=60)).build([a], cur, market, equity=100_000,
                                                               other_exposure=1_000.0)
    # 50 shares is the volatility size of a $100 name with a $2 ATR. H1 80 -> 50 and H4 20 -> 50 (resized, the
    # reduction first); H2 48 is within 10% of 50 (band); H3 has no ATR (kept). X is no longer listed: sold. S: the
    # weight 2 counts as 1 (200 shares), the name cap leaves $10,000 beside o's $5,000 of S, and its sector (10%)
    # $5,000: 50. N2: $100 x 1 / $500 ATR is below one share. N4 wants 100, its sector (with H4) has room for 50; N7
    # then none. N5 wants 200, name cap 150, sector 100. Q, R, Z: no usable weight
    assert plan_of(p) == {
        "targets": {("a", "H1"): 50, ("a", "H2"): 48, ("a", "H3"): 10, ("a", "H4"): 50, ("a", "N1"): 25,
                    ("a", "N4"): 50, ("a", "N5"): 100, ("a", "N6"): 50, ("a", "N8"): 50, ("a", "S"): 50,
                    ("a", "X"): 0},
        "orders": {("a", "H1"): -30, ("a", "H4"): 30, ("a", "N1"): 25, ("a", "N4"): 50, ("a", "N5"): 100,
                   ("a", "N6"): 50, ("a", "N8"): 50, ("a", "S"): 50, ("a", "X"): -5},
        "sequence": [("a", "X"), ("a", "H1"), ("a", "H4"), ("a", "S"), ("a", "N1"), ("a", "N4"), ("a", "N5"),
                     ("a", "N6"), ("a", "N8")],
        "binding": {("a", "H1"): "resize", ("a", "H2"): "band", ("a", "H3"): "no_data", ("a", "H4"): "resize",
                    ("a", "N1"): "vol", ("a", "N2"): "unaffordable", ("a", "N3"): "no_data", ("a", "N4"): "sector",
                    ("a", "N5"): "sector", ("a", "N6"): "vol", ("a", "N7"): "sector", ("a", "N8"): "vol",
                    ("a", "S"): "sector", ("a", "X"): "exit"},
        "skipped": [Skip("a", "H3", "no_data", "price or ATR(20) missing"),
                    Skip("a", "N2", "unaffordable", "the size is below one share"),
                    Skip("a", "N3", "no_data", "price or ATR(20) missing"),
                    Skip("a", "N7", "sector", "")],
        "exposure": Exposure(gross=57_300.0, overnight=56_300.0,
                             sectors={"h1": 5_000.0, "h2": 4_800.0, "h3": 1_000.0, "h4": 10_000.0, "n1": 2_500.0,
                                      "n5": 10_000.0, "n6": 5_000.0, "n8": 5_000.0, "s": 10_000.0, "y": 3_000.0},
                             gap_loss=5_680.0)}


def test_ranked_cut_to_the_gross_room_stops_the_buying():
    market = {s: inst(sector=s) for s in "ABCD"}
    a = TargetList("a", D, {"A": 1.0, "B": 1.0, "C": 1.0})
    p = ranked(lim(max_gross_pct=10)).build([a], {("o", "D"): 20}, market, equity=100_000, other_exposure=1_500.0)
    # $10,000 less o's $2,000 and $1,500 intraday: A gets 50, B the 15 left (and buying stops), C nothing
    assert plan_of(p) == {
        "targets": {("a", "A"): 50, ("a", "B"): 15}, "orders": {("a", "A"): 50, ("a", "B"): 15},
        "sequence": [("a", "A"), ("a", "B")],
        "binding": {("a", "A"): "vol", ("a", "B"): "gross", ("a", "C"): "gross"},
        "skipped": [Skip("a", "C", "gross", "")],
        "exposure": Exposure(gross=10_000.0, overnight=8_500.0, sectors={"A": 5_000.0, "B": 1_500.0, "D": 2_000.0},
                             gap_loss=850.0)}


@pytest.mark.parametrize("up", [None, False, True])
def test_ranked_trend_filter_reads_index_up(up):
    market = {"A": inst(sector="a"), "B": inst(sector="b"), "C": inst(sector="c")}
    f = TargetList("f", D, {"A": 1.0, "B": 1.0}, index_filter=True)
    g = TargetList("g", D, {"C": 1.0})
    p = ranked(lim()).build([f, g], {("f", "A"): 10}, market, equity=100_000, index_up=up)
    if up is True:  # the index is above its average: f's names grow
        assert p.targets == {("f", "A"): 50, ("f", "B"): 50, ("g", "C"): 50}
        assert p.binding == {("f", "A"): "resize", ("f", "B"): "vol", ("g", "C"): "vol"} and p.skipped == []
    else:  # below or unknown: f's held name stays, its new name is not bought; g is not filtered
        assert p.targets == {("f", "A"): 10, ("g", "C"): 50} and p.orders == {("g", "C"): 50}
        assert p.binding == {("f", "A"): "trend", ("f", "B"): "trend", ("g", "C"): "vol"}
        assert p.skipped == [Skip("f", "B", "trend", "")]


def test_ranked_max_names_counts_the_book():
    market = {s: inst(sector=s) for s in "ABCDE"}
    a = TargetList("a", D, {"B": 1.0, "C": 1.0, "D": 1.0})
    b = TargetList("b", D, {"E": 1.0})
    p = ranked(lim(max_names=3)).build([a, b], {("a", "A"): 50}, market, equity=100_000)
    # A is sold (not listed), so B, C, D make three names; b's E is the fourth
    assert p.targets == {("a", "A"): 0, ("a", "B"): 50, ("a", "C"): 50, ("a", "D"): 50}
    assert p.binding == {("a", "A"): "exit", ("a", "B"): "vol", ("a", "C"): "vol", ("a", "D"): "vol",
                         ("b", "E"): "max_names"}
    assert p.skipped == [Skip("b", "E", "max_names", "")]
    assert p.sequence == [("a", "A"), ("a", "B"), ("a", "C"), ("a", "D")]


def test_ranked_cash_reserve_refused_name_is_counted_then_cash_stops_the_buying():
    market = {"A": inst(sector="a"), "B": inst(sector="b", can_open=False), "C": inst(sector="c"),
              "D": inst(sector="d"), "X": inst(sector="x")}
    a = TargetList("a", D, {"A": 1.0, "B": 1.0, "C": 1.0, "D": 1.0})
    pb = ranked(lim(), cash_reserve=0.05)
    p = pb.build([a], {("a", "X"): 20}, market, equity=100_000, cash=10_000.0)
    # money: $10,000 + the sale of X $2,000 - 5% reserve = $7,000. A takes $5,000; B is sized to the $2,000 left (as
    # the harness does) and refused; the cash is spent, so C and D stop on "cash"
    assert plan_of(p) == {
        "targets": {("a", "A"): 50, ("a", "X"): 0}, "orders": {("a", "A"): 50, ("a", "X"): -20},
        "sequence": [("a", "X"), ("a", "A")],
        "binding": {("a", "A"): "vol", ("a", "B"): "refused", ("a", "C"): "cash", ("a", "D"): "cash",
                    ("a", "X"): "exit"},
        "skipped": [Skip("a", "B", "refused", "no new position in this name now"), Skip("a", "C", "cash", ""),
                    Skip("a", "D", "cash", "")],
        "exposure": Exposure(gross=5_000.0, overnight=5_000.0, sectors={"a": 5_000.0}, gap_loss=500.0)}
    with pytest.raises(ValueError, match="^the ranked fill with a cash reserve needs the account's cash$"):
        pb.build([a], {}, market, equity=100_000)


def test_ranked_budget_reaches_the_outer_guard():
    market = {s: inst(sector=s) for s in "AB"}
    a = TargetList("a", D, {"A": 1.0, "B": 1.0})
    p = ranked(lim()).build([a], {}, market, equity=100_000, budgets={"a": 7})
    # the ranked pass buys 50 + 50; a's budget is $7,000: the last purchase is cut to 20
    assert p.targets == {("a", "A"): 50, ("a", "B"): 20} and p.guarded == {("a", "B"): "budget"}
    assert p.binding[("a", "B")] == "guard:budget"


# ------------------------------------------------------------------ _index (#458): the index holding
ILIM = lim(max_index_pct=20)
SPY = inst(px=500.0, atr=5.0, sector="idx")
IMKT = {"A": inst(sector="a"), "SPY": SPY}


def test_index_bought_last_to_its_cap():
    p = ranked(ILIM, index_symbol="SPY").build([TargetList("c", D, {"SPY": 1.0, "A": 1.0})], {}, IMKT, equity=100_000)
    assert plan_of(p) == {
        "targets": {("c", "A"): 50, ("c", "SPY"): 40}, "orders": {("c", "A"): 50, ("c", "SPY"): 40},
        "sequence": [("c", "A"), ("c", "SPY")], "binding": {("c", "A"): "vol", ("c", "SPY"): "index"},
        "skipped": [],
        "exposure": Exposure(gross=25_000.0, overnight=25_000.0, sectors={"a": 5_000.0, "idx": 20_000.0},
                             gap_loss=2_500.0)}


def test_index_kept_within_its_band():
    p = ranked(ILIM, index_symbol="SPY").build([TargetList("c", D, {"SPY": 1.0, "A": 1.0})], {("c", "SPY"): 38},
                                               IMKT, equity=100_000)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 38} and p.orders == {("c", "A"): 50}
    assert p.binding[("c", "SPY")] == "index_band" and p.sequence == [("c", "A")]


def test_index_at_its_target_is_not_a_band_and_one_share_held_is_kept():
    pb = ranked(ILIM, index_symbol="SPY")
    p = pb.build([TargetList("c", D, {"SPY": 1.0, "A": 1.0})], {("c", "SPY"): 40}, IMKT, equity=100_000)
    assert p.targets[("c", "SPY")] == 40 and p.binding[("c", "SPY")] == "index" and p.orders == {("c", "A"): 50}
    # a 0.025 weight: $500 of room, one share; one share held is that target
    p = pb.build([TargetList("c", D, {"SPY": 0.025})], {("c", "SPY"): 1}, IMKT, equity=100_000)
    assert p.targets == {("c", "SPY"): 1} and p.binding == {("c", "SPY"): "index"} and p.orders == {}


def test_index_band_edge_exactly_ten_percent():
    pb = ranked(ILIM, index_symbol="SPY")
    p = pb.build([TargetList("c", D, {"SPY": 1.0})], {("c", "SPY"): 36}, IMKT, equity=100_000)  # 4 = 10% of 40
    assert p.targets == {("c", "SPY"): 36} and p.binding == {("c", "SPY"): "index_band"}
    p = pb.build([TargetList("c", D, {"SPY": 1.0})], {("c", "SPY"): 35}, IMKT, equity=100_000)
    assert p.targets == {("c", "SPY"): 40} and p.binding == {("c", "SPY"): "index"}


def test_index_held_above_its_cap_is_not_kept_by_the_band():
    lim_ = lim(max_index_pct=20, max_gross_pct=20)
    # gross $20,000 = the index cap; held 41 ($20,500) is within 10% of 40, but above both
    p = ranked(lim_, index_symbol="SPY").build([TargetList("c", D, {"SPY": 1.0})], {("c", "SPY"): 41}, IMKT,
                                               equity=100_000)
    assert p.targets == {("c", "SPY"): 40} and p.orders == {("c", "SPY"): -1}
    assert p.binding == {("c", "SPY"): "index"}  # the index cap and the room tie: the first named
    # the room at the cap exactly: 40 held at the edge is kept
    p = ranked(lim(max_index_pct=20, max_gross_pct=21), index_symbol="SPY").build(
        [TargetList("c", D, {"SPY": 1.0})], {("c", "SPY"): 40}, IMKT, equity=100_000)
    assert p.targets == {("c", "SPY"): 40} and p.orders == {}


def test_index_reduced_right_after_the_sales():
    pb = ranked(ILIM, index_symbol="SPY")
    p = pb.build([TargetList("c", D, {"SPY": 0.5, "A": 1.0})], {("c", "SPY"): 38, ("c", "X"): 5},
                 {**IMKT, "X": inst(sector="x")}, equity=100_000)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 20, ("c", "X"): 0}
    assert p.sequence == [("c", "X"), ("c", "SPY"), ("c", "A")]
    assert p.orders == {("c", "X"): -5, ("c", "SPY"): -18, ("c", "A"): 50}


def test_index_held_and_no_longer_listed_is_sold():
    p = ranked(ILIM, index_symbol="SPY").build([TargetList("c", D, {"A": 1.0})], {("c", "SPY"): 38}, IMKT,
                                               equity=100_000)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 0} and p.binding[("c", "SPY")] == "index"
    assert p.sequence == [("c", "SPY"), ("c", "A")] and p.skipped == []
    # held by a rule that sent no list: not the plan's to sell
    p = ranked(ILIM, index_symbol="SPY").build([TargetList("d", D, {"A": 1.0})], {("c", "SPY"): 38}, IMKT,
                                               equity=100_000)
    assert ("c", "SPY") not in p.targets and p.exposure.sectors["idx"] == 19_000.0


def test_index_refused_and_without_a_price():
    c = TargetList("c", D, {"SPY": 1.0, "A": 1.0})
    pb = ranked(ILIM, index_symbol="SPY")
    p = pb.build([c], {}, {**IMKT, "SPY": inst(px=500.0, atr=5.0, sector="idx", can_open=False)}, equity=100_000)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 0} and p.binding[("c", "SPY")] == "refused"
    assert p.skipped == [Skip("c", "SPY", "refused", "no new position in this name now")]
    p = pb.build([c], {}, {"A": IMKT["A"]}, equity=100_000)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 0} and p.binding[("c", "SPY")] == "no_data"
    assert p.skipped == [Skip("c", "SPY", "no_data", "price missing")]
    p = pb.build([c], {}, {**IMKT, "SPY": inst(px=0.0, atr=5.0, sector="idx")}, equity=100_000)
    assert p.binding[("c", "SPY")] == "no_data"


def test_index_sized_to_the_cash_including_the_index_held():
    pb = ranked(ILIM, index_symbol="SPY", cash_reserve=0.0)
    p = pb.build([TargetList("c", D, {"SPY": 1.0, "A": 1.0})], {("c", "SPY"): 10}, IMKT, equity=100_000, cash=8_000.0)
    # $8,000 + the index held $5,000 - A's $5,000 = $8,000: 16 shares
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 16} and p.binding[("c", "SPY")] == "index_cash"


def test_index_sized_to_the_gap_loss_left():
    pb = ranked(lim(max_index_pct=20, max_gap_loss_pct=2), index_symbol="SPY")
    p = pb.build([TargetList("c", D, {"SPY": 1.0, "A": 1.0})], {("o", "B"): 10}, {**IMKT, "B": inst(atr=5.0)},
                 equity=100_000)
    # $2,000 of gap loss: A 50 x $10 and o's B 10 x $15 (3 ATR) leave $1,350; SPY loses $50 a share: 27
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 27} and p.binding[("c", "SPY")] == "index_gap"


def test_index_without_room_is_logged():
    pb = ranked(lim(max_index_pct=20, max_gross_pct=5), index_symbol="SPY")
    p = pb.build([TargetList("c", D, {"SPY": 1.0, "A": 1.0})], {}, IMKT, equity=100_000)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 0}
    assert p.skipped == [Skip("c", "SPY", "index_exposure", "")] and p.binding[("c", "SPY")] == "index_exposure"
    p = pb.build([TargetList("c", D, {"SPY": 0.0, "A": 1.0})], {}, IMKT, equity=100_000)  # weight 0: not logged
    assert p.skipped == []


def test_index_counts_as_a_name():
    market = {**IMKT, "B": inst(sector="b")}
    p = ranked(lim(max_index_pct=20, max_names=2), index_symbol="SPY").build(
        [TargetList("c", D, {"SPY": 1.0, "A": 1.0, "B": 1.0})], {}, market, equity=100_000)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 40} and p.skipped == [Skip("c", "B", "max_names", "")]
    p = ranked(lim(max_names=2), index_symbol="SPY").build(  # no index cap: the index is no name
        [TargetList("c", D, {"SPY": 1.0, "A": 1.0, "B": 1.0})], {}, market, equity=100_000)
    assert p.targets[("c", "B")] == 50


def test_index_weight_is_clamped_and_must_be_a_number():
    pb = ranked(ILIM, index_symbol="SPY")
    for w, n in ((2.0, 40), ("1", 0), (math.nan, 0)):
        assert pb.build([TargetList("c", D, {"SPY": w})], {}, IMKT, equity=100_000).targets == {("c", "SPY"): n}


def test_index_named_twice_or_by_another_sleeve_is_refused():
    pb = ranked(ILIM, index_symbol="SPY")
    with pytest.raises(ValueError, match="may be named by one list and held by one sleeve only"):
        pb.build([TargetList("c", D, {"SPY": 1.0}), TargetList("d", D, {"SPY": 1.0})], {}, IMKT, equity=100_000)
    with pytest.raises(ValueError, match="may be named by one list and held by one sleeve only"):
        pb.build([TargetList("c", D, {"SPY": 1.0})], {("c", "SPY"): 1, ("d", "SPY"): 1}, IMKT, equity=100_000)
    with pytest.raises(ValueError, match="^the index SPY is held by c and listed by d$"):
        pb.build([TargetList("d", D, {"SPY": 1.0})], {("c", "SPY"): 1}, IMKT, equity=100_000)


# ------------------------------------------------------------------ second pass (the re-run's survivors)
BIG = 1e9  # equity at which the tolerance (1e-9 x equity) is exactly $1: an edge that whole dollars can reach


def test_fits_takes_a_book_over_by_exactly_the_tolerance():
    lim_ = BookLimits(atr_risk_pct=0.1, max_name_pct=15, max_overnight_pct=50, max_sector_pct=30)
    one = {f"N{i}": mk(px=1.0, atr=0.01, sector=f"s{i}") for i in range(8)}
    gross = {("m", f"N{i}"): 140_000_000 for i in range(7)}  # $980,000,000 = 98% of $1e9
    assert fits({**gross, ("m", "N6"): 140_000_001}, one, eq=BIG)  # $1 over: forgiven
    assert not fits({**gross, ("m", "N6"): 140_000_002}, one, eq=BIG)
    night = {("m", f"N{i}"): 125_000_000 for i in range(4)}  # $500,000,000 = 50%
    assert fits({**night, ("m", "N3"): 125_000_001}, one, lim=lim_, eq=BIG)
    tech = {f"T{i}": mk(px=1.0, atr=0.01, sector="tech") for i in range(3)}
    assert fits({("m", "T0"): 100_000_000, ("m", "T1"): 100_000_000, ("m", "T2"): 100_000_001}, tech, eq=BIG)
    gap = {f"G{i}": mk(px=1.0, atr=0.05, sector=f"g{i}") for i in range(8)}  # 3 ATR = $0.15 a share
    book = {("m", f"G{i}"): 100_000_000 for i in range(8)}  # $120,000,000 of gap loss, 12%
    ex = exposures(book, gap)
    assert fits(book, gap, eq=BIG) == (ex.gap_loss <= 120_000_000 + 1)
    assert fits({("a", "N0"): 75_000_000, ("b", "N0"): 75_000_001}, one, eq=BIG)  # name cap $150,000,000 + $1
    assert fits({("a", "N0"): 100_000_000, ("a", "N1"): 100_000_001}, one, budgets={"a": 20}, active={"a"}, eq=BIG)


def test_fits_a_budget_of_a_rule_that_holds_nothing():
    assert fits({("a", "A"): 10}, {"A": mk()}, budgets={"a": 10, "z": 0}, active={"a", "z"})


def test_index_ceiling_bounds_and_type():
    lim_ = BookLimits(atr_risk_pct=0.1, max_name_pct=15, max_sector_pct=30, max_index_pct=20)
    assert PortfolioBuilder(lim_, fill="ranked", index_symbol="SPY", index_ceiling_pct=97).index_ceiling_pct == 97
    for x in (27, 100, 97.5, True, "50", None.__class__):
        with pytest.raises(ValueError, match=r"^index_ceiling_pct=.* must be above 27 and at most 97$"):
            PortfolioBuilder(lim_, fill="ranked", index_symbol="SPY", index_ceiling_pct=x)
    with pytest.raises(ValueError, match="^index_ceiling_pct is for the index mode"):
        PortfolioBuilder(lim_, fill="ranked", index_ceiling_pct=50)


def test_the_builders_value_errors_are_whole():
    with pytest.raises(ValueError, match=r"^k must be > 0 and band in \[0, 1\)$"):
        PortfolioBuilder(LIM, k=0)
    with pytest.raises(ValueError, match=r"^sleeve_budget_pct is for the index mode, in \[0, 100\]$"):
        PortfolioBuilder(LIM, fill="ranked", sleeve_budget_pct=5)


def test_guard_passes_a_held_position_at_its_size_and_cuts_a_one_share_growth():
    market = {f"N{i}": mk() for i in range(7)}
    market["Y"] = mk()
    base = {("m", f"N{i}"): 140 for i in range(7)}  # $98,000: the gross room
    tgt, g = guards({**base, ("m", "Y"): 5}, market, cur={("m", "Y"): 5})  # Y held at 5, last: not cut, not marked
    assert tgt[("m", "Y")] == 5 and tgt[("m", "N6")] == 135 and g == {("m", "N6"): "gross"}
    tgt, g = guards({**base, ("m", "Y"): 6}, market, cur={("m", "Y"): 5})  # Y grows by one share: cut first
    assert tgt[("m", "Y")] == 5 and tgt[("m", "N6")] == 135 and g == {("m", "Y"): "gross", ("m", "N6"): "gross"}


def test_ranked_a_one_share_buy_is_an_order():
    market = {"A": inst(px=5_000.0, atr=50.0, sector="a")}  # 100,000 x 0.1% / $50 = 2 shares; the name cap 3
    p = ranked(lim(max_gross_pct=6)).build([TargetList("a", D, {"A": 1.0})], {}, market, equity=100_000)
    assert p.targets == {("a", "A"): 1} and p.orders == {("a", "A"): 1} and p.sequence == [("a", "A")]
    assert p.binding == {("a", "A"): "gross"}


def test_ranked_size_takes_another_sleeves_dollars_off_the_name_cap():
    market = {"A": inst(px=200.0, atr=0.5, sector="a")}
    # b holds 25 x $200 = $5,000 of A; the name cap $15,000 leaves $10,000: 50 shares (the volatility size is 200)
    p = ranked(lim()).build([TargetList("a", D, {"A": 1.0})], {("b", "A"): 25}, market, equity=100_000)
    assert p.targets == {("a", "A"): 50}
    p = ranked(lim()).build([TargetList("a", D, {"A": 0.5})], {}, {"A": inst(px=10.0, atr=1.0, sector="a")},
                            equity=100_000)
    assert p.targets == {("a", "A"): 50}  # 100,000 x 0.1% x 0.5 / $1


def test_ranked_a_resize_up_stops_on_the_room_and_names_what_stopped_it():
    market = {"A": inst(sector="a"), "B": inst(sector="b"), "C": inst(sector="a")}
    # gross 6%: A held 10 wants 50, B held 20 wants 50; reductions first, then the room left decides
    p = ranked(lim(max_gross_pct=6)).build([TargetList("a", D, {"A": 1.0, "B": 1.0})],
                                           {("a", "A"): 10, ("a", "B"): 20}, market, equity=100_000)
    assert p.targets == {("a", "A"): 10, ("a", "B"): 50} and p.binding == {("a", "A"): "gross", ("a", "B"): "resize"}
    # the sector: A's sector (with o's C) is full, so A stays; B still resizes
    p = ranked(lim(max_sector_pct=5)).build([TargetList("a", D, {"A": 1.0, "B": 1.0})],
                                            {("a", "A"): 10, ("a", "B"): 20, ("o", "C"): 40}, market,
                                            equity=100_000)
    assert p.targets == {("a", "A"): 10, ("a", "B"): 50} and p.binding == {("a", "A"): "sector", ("a", "B"): "resize"}
    # a cash reserve: what stops A is the cash
    p = ranked(lim(), cash_reserve=0.0).build([TargetList("a", D, {"A": 1.0, "B": 1.0})],
                                              {("a", "A"): 10, ("a", "B"): 20}, market, equity=100_000, cash=3_000.0)
    assert p.targets == {("a", "A"): 10, ("a", "B"): 50} and p.binding == {("a", "A"): "cash", ("a", "B"): "resize"}


def test_ranked_intraday_exposure_takes_room():
    market = {"A": inst(sector="a")}
    p = ranked(lim(max_gross_pct=5)).build([TargetList("a", D, {"A": 1.0})], {}, market, equity=100_000,
                                           other_exposure=0.5)
    assert p.targets == {("a", "A"): 49}  # $5,000 less $0.50: 49 whole shares
