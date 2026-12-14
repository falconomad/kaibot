"""#546 (weekly mutation testing), target `sizing` (risk/portfolio.py), second pass: the survivors left after #1063
and #1077. Mostly the edges the first pass did not reach: one-share positions, a sub-dollar room or price (a
`max(x, 0.0)` floor, or a `> 0` that a fraction of a dollar meets), an ATR of infinity, the labels that say what
stopped a name, and the outer bounds of the index's band. Each test states the whole outcome that matters."""

import math
from datetime import date

from kaibot.risk.gate import BookLimits
from kaibot.risk.portfolio import Instrument, PortfolioBuilder, Skip
from kaibot.strategies.base import TargetList

D = date(2026, 8, 3)
EQ = 100_000


def lim(**kw):
    base = dict(atr_risk_pct=0.1, max_name_pct=15, max_gross_pct=100, max_overnight_pct=100, max_sector_pct=30,
                max_names=20, min_cash_pct=2, max_gap_loss_pct=12)
    return BookLimits(**{**base, **kw})


def inst(px=100.0, atr=2.0, sector="x", **kw):
    return Instrument(px=px, atr20=atr, sector=sector, **kw)


def T(strategy, weights, **kw):
    return TargetList(strategy, D, weights, **kw)


def pro(lim_=None, **kw):
    return PortfolioBuilder(lim_ or lim(), **kw)


def ranked(lim_=None, **kw):
    return PortfolioBuilder(lim_ or lim(), fill="ranked", **kw)


PENNY = inst(px=0.5, atr=0.05, sector="p")  # $0.50 a share


# ------------------------------------------------------------------ the pro-rata fill (`build`)
def test_a_zero_weight_without_data_is_neither_skipped_nor_held():
    p = pro().build([T("a", {"Z": 0.0, "F": 1.0})], {}, {"F": inst(sector="f")}, equity=EQ)
    assert p.targets == {("a", "F"): 50} and p.skipped == [] and ("a", "Z") not in p.binding


def test_one_share_held_without_an_atr_is_kept():
    p = pro().build([T("a", {"N": 1.0})], {("a", "N"): 1}, {"N": inst(atr=math.nan)}, equity=EQ)
    assert p.targets == {("a", "N"): 1} and p.orders == {}
    assert p.skipped == [Skip("a", "N", "no_data", "price or ATR(20) missing")]


def test_a_sub_dollar_want_is_cut_by_a_full_book_too():
    """o's $10,000 fills the 10% gross cap. P's $0.80 want (1.6 shares at $0.50) is cut with the rest: no share."""
    m = {"P": PENNY, "F": inst(sector="f")}
    p = pro(lim(max_gross_pct=10)).build([T("a", {"P": 0.0008})], {("o", "F"): 100}, m, equity=EQ)
    assert p.targets == {("a", "P"): 0} and p.binding == {("a", "P"): "gross"}
    assert p.skipped == [Skip("a", "P", "gross", "")]
    p = pro(lim(max_gross_pct=10)).build([T("a", {"P": 0.08})], {("o", "F"): 100}, m, equity=EQ)  # $80 want
    assert p.targets == {("a", "P"): 0} and p.binding == {("a", "P"): "gross"}


def test_max_names_counts_only_names_that_want_shares():
    """An exit (held, not listed: want 0) takes no slot from a new name."""
    m = {"X": inst(sector="x"), "Y": inst(sector="y")}
    p = pro(lim(max_names=1)).build([T("a", {"Y": 1.0})], {("a", "X"): 10}, m, equity=EQ)
    assert p.targets == {("a", "X"): 0, ("a", "Y"): 50} and p.binding == {("a", "X"): "exit", ("a", "Y"): "vol"}


def test_max_names_breaks_a_tie_of_weight_by_the_larger_position():
    m = {"Y": inst(sector="y", atr=2.0), "W": inst(sector="w", atr=4.0)}  # $5,000 against $2,500
    p = pro(lim(max_names=1)).build([T("a", {"Y": 1.0, "W": 1.0})], {}, m, equity=EQ)
    assert p.targets == {("a", "W"): 0, ("a", "Y"): 50} and p.binding[("a", "W")] == "max_names"


def test_a_sub_dollar_want_left_out_by_max_names_says_so():
    m = {"Y": inst(sector="y"), "Q": PENNY}
    p = pro(lim(max_names=1)).build([T("a", {"Y": 1.0, "Q": 0.0008})], {}, m, equity=EQ)
    assert p.targets == {("a", "Q"): 0, ("a", "Y"): 50}
    assert p.binding[("a", "Q")] == "max_names" and p.skipped == [Skip("a", "Q", "max_names", "")]


def test_the_sector_cap_is_a_percent_of_equity():
    m = {"S1": inst(sector="s", atr=0.5), "S2": inst(sector="s", atr=0.5)}
    p = pro(lim(max_sector_pct=20)).build([T("a", {"S1": 1.0, "S2": 1.0})], {}, m, equity=EQ)
    assert p.targets == {("a", "S1"): 100, ("a", "S2"): 100}  # $20,000 shared: $10,000 each
    assert p.binding == {("a", "S1"): "sector", ("a", "S2"): "sector"}


def test_the_gross_room_without_intraday_exposure_is_the_whole_cap():
    p = pro(lim(max_gross_pct=10)).build([T("a", {"S1": 1.0})], {}, {"S1": inst(atr=0.5)}, equity=EQ)
    assert p.targets == {("a", "S1"): 100} and p.binding == {("a", "S1"): "gross"}  # $10,000 to the cent


def test_the_overnight_room_takes_the_kept_positions_off():
    m = {"S1": inst(sector="s", atr=0.5), "F": inst(sector="f")}
    p = pro(lim(max_overnight_pct=10)).build([T("a", {"S1": 1.0})], {("o", "F"): 20}, m, equity=EQ)
    assert p.targets == {("a", "S1"): 80} and p.binding == {("a", "S1"): "overnight"}  # $10,000 - o's $2,000


def test_a_one_share_buy_is_in_the_sequence():
    p = pro().build([T("a", {"P": 1.0})], {}, {"P": inst(atr=100.0)}, equity=EQ)
    assert p.targets == {("a", "P"): 1} and p.orders == {("a", "P"): 1} and p.sequence == [("a", "P")]


# ------------------------------------------------------------------ the ranked fill (`_ranked`)
def test_ranked_half_a_dollar_of_intraday_exposure_takes_a_share():
    p = ranked(lim(max_gross_pct=10)).build([T("a", {"S1": 1.0})], {}, {"S1": inst(atr=0.5)}, equity=EQ,
                                            other_exposure=0.5)
    assert p.targets == {("a", "S1"): 99} and p.binding == {("a", "S1"): "gross"}


def test_ranked_an_index_listed_at_weight_zero_is_no_name():
    m = {"A": inst(sector="a"), "SPY": inst(px=500.0, atr=5.0, sector="idx")}
    p = ranked(lim(max_index_pct=20, max_names=1), index_symbol="SPY").build([T("c", {"SPY": 0.0, "A": 1.0})], {}, m,
                                                                             equity=EQ)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 0} and p.skipped == []


def test_ranked_a_full_book_buys_no_penny_stock():
    m = {"P": inst(px=0.5, atr=0.01, sector="p"), "F": inst(sector="f")}
    p = ranked(lim(max_gross_pct=10)).build([T("a", {"P": 1.0})], {("o", "F"): 100}, m, equity=EQ)
    assert p.targets == {} and p.binding == {("a", "P"): "gross"} and p.guarded == {}
    assert p.skipped == [Skip("a", "P", "gross", "")]


def test_ranked_no_cash_buys_no_penny_stock():
    m = {"P": inst(px=0.5, atr=0.01, sector="p")}
    p = ranked(cash_reserve=0.0).build([T("a", {"P": 1.0})], {}, m, equity=EQ, cash=0.0)
    assert p.targets == {} and p.skipped == [Skip("a", "P", "cash", "")]


def test_ranked_a_full_book_and_no_cash_is_the_gross_cap_that_stopped_it():
    m = {"P": inst(px=0.5, atr=0.01, sector="p"), "F": inst(sector="f")}
    p = ranked(lim(max_gross_pct=10), cash_reserve=0.0).build([T("a", {"P": 1.0})], {("o", "F"): 100}, m, equity=EQ,
                                                              cash=0.0)
    assert p.targets == {} and p.skipped == [Skip("a", "P", "gross", "")]


def test_ranked_a_full_sector_takes_no_penny_stock():
    m = {"P": inst(px=0.5, atr=0.01, sector="f"), "F": inst(sector="f")}
    p = ranked(lim(max_sector_pct=10)).build([T("a", {"P": 1.0})], {("o", "F"): 100}, m, equity=EQ)
    assert p.targets == {} and p.skipped == [Skip("a", "P", "sector", "")]


def test_ranked_cut_where_the_cash_and_the_cap_allow_the_same_shares_is_the_cap():
    m = {"S1": inst(atr=0.5)}
    p = ranked(lim(max_gross_pct=5), cash_reserve=0.0).build([T("a", {"S1": 1.0})], {}, m, equity=EQ, cash=5_000.0)
    assert p.targets == {("a", "S1"): 50} and p.binding == {("a", "S1"): "gross"}
    p = ranked(lim(max_gross_pct=5), cash_reserve=0.0).build([T("a", {"S1": 1.0})], {}, m, equity=EQ, cash=6_000.0)
    assert p.binding == {("a", "S1"): "gross"}
    p = ranked(lim(max_gross_pct=5), cash_reserve=0.0).build([T("a", {"S1": 1.0})], {}, m, equity=EQ, cash=4_000.0)
    assert p.targets == {("a", "S1"): 40} and p.binding == {("a", "S1"): "cash"}


def test_ranked_a_resize_up_with_one_share_of_room_and_a_full_sector_is_the_sector():
    m = {"H": inst(sector="s", atr=1.0)}
    p = ranked(lim(max_sector_pct=5, max_gross_pct=5.1)).build([T("a", {"H": 1.0})], {("a", "H"): 50}, m, equity=EQ)
    assert p.targets == {("a", "H"): 50} and p.binding == {("a", "H"): "sector"} and p.orders == {}


def test_ranked_a_resize_its_sector_stops_lets_the_next_resize_go():
    m = {"H": inst(sector="s", atr=1.0), "K": inst(sector="k", atr=0.8)}
    p = ranked(lim(max_sector_pct=5)).build([T("a", {"H": 1.0, "K": 1.0})], {("a", "H"): 50, ("a", "K"): 40}, m,
                                            equity=EQ)
    assert p.targets == {("a", "H"): 50, ("a", "K"): 50} and p.orders == {("a", "K"): 10}
    assert p.binding == {("a", "H"): "sector", ("a", "K"): "resize"}


def test_ranked_a_filtered_rules_resize_lets_the_next_rules_resize_go():
    m = {"H": inst(sector="s", atr=1.0), "K": inst(sector="k", atr=1.0)}
    a = T("a", {"H": 1.0}, index_filter=True)
    b = T("b", {"K": 1.0})
    p = ranked().build([a, b], {("a", "H"): 40, ("b", "K"): 30}, m, equity=EQ, index_up=False)
    assert p.targets == {("a", "H"): 40, ("b", "K"): 100}
    assert p.binding == {("a", "H"): "trend", ("b", "K"): "resize"}


def test_ranked_no_room_stops_the_buying_and_says_so_for_every_name_after():
    m = {"F": inst(sector="f"), "A": inst(sector="a"), "B": inst(px=10.0, atr=0.2, sector="b")}
    p = ranked(lim(max_gross_pct=10)).build([T("a", {"A": 1.0, "B": 1.0})], {("o", "F"): 99}, m, equity=EQ,
                                            other_exposure=50.0)
    # $50 left: no share of A at $100, and buying stops there, though B at $10 would fit
    assert p.targets == {} and p.binding == {("a", "A"): "gross", ("a", "B"): "gross"}
    assert p.skipped == [Skip("a", "A", "gross", ""), Skip("a", "B", "gross", "")]


def test_ranked_a_name_cut_to_the_room_stops_the_buying():
    m = {"A": inst(sector="a", atr=0.5), "C": inst(px=10.0, atr=0.2, sector="c")}
    p = ranked(lim(max_gross_pct=10)).build([T("a", {"A": 1.0, "C": 1.0})], {}, m, equity=EQ, other_exposure=50.0)
    # $9,950: A 99 shares, $50 left that C at $10 would fit, but buying stopped at A's cut
    assert p.targets == {("a", "A"): 99} and p.binding == {("a", "A"): "gross", ("a", "C"): "gross"}
    assert p.skipped == [Skip("a", "C", "gross", "")]


# ------------------------------------------------------------------ the index (`_index`)
ILIM = lim(max_index_pct=20)
SPY = inst(px=500.0, atr=5.0, sector="idx")
IMKT = {"A": inst(sector="a"), "SPY": SPY}


def index(lim_=ILIM, **kw):
    return ranked(lim_, index_symbol="SPY", **kw)


def test_index_one_share_that_may_not_be_opened_is_refused():
    m = {"SPY": inst(px=500.0, atr=5.0, sector="idx", can_open=False)}
    p = index().build([T("c", {"SPY": 0.025})], {}, m, equity=EQ)  # $500 of room: one share
    assert p.targets == {("c", "SPY"): 0} and p.binding == {("c", "SPY"): "refused"}
    assert p.skipped == [Skip("c", "SPY", "refused", "no new position in this name now")]


def test_index_without_room_is_that_room_even_when_it_may_not_be_opened():
    m = {**IMKT, "SPY": inst(px=500.0, atr=5.0, sector="idx", can_open=False)}
    p = index(lim(max_index_pct=20, max_gross_pct=5)).build([T("c", {"SPY": 1.0, "A": 1.0})], {}, m, equity=EQ)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 0} and p.binding[("c", "SPY")] == "index_exposure"
    assert p.skipped == [Skip("c", "SPY", "index_exposure", "")]


def test_index_band_keeps_a_holding_above_its_weights_room_that_fits_every_other_room():
    p = index().build([T("c", {"SPY": 0.5})], {("c", "SPY"): 21}, IMKT, equity=EQ)  # target 20 ($10,000)
    assert p.targets == {("c", "SPY"): 21} and p.binding == {("c", "SPY"): "index_band"} and p.orders == {}


def test_index_band_never_keeps_a_holding_above_the_index_cap():
    p = index().build([T("c", {"SPY": 1.0})], {("c", "SPY"): 41}, IMKT, equity=EQ)  # $20,500 > $20,000
    assert p.targets == {("c", "SPY"): 40} and p.binding == {("c", "SPY"): "index"} and p.orders == {("c", "SPY"): -1}


def test_index_band_keeps_a_holding_exactly_at_the_index_cap():
    p = index().build([T("c", {"SPY": 0.99})], {("c", "SPY"): 40}, IMKT, equity=EQ)  # target 39, held $20,000
    assert p.targets == {("c", "SPY"): 40} and p.binding == {("c", "SPY"): "index_band"} and p.orders == {}


def test_index_band_keeps_a_holding_exactly_at_the_cash_room():
    p = index(cash_reserve=0.0, band=0.2).build([T("c", {"SPY": 0.2375})], {("c", "SPY"): 10}, IMKT, equity=EQ,
                                                 cash=0.0)
    # the cash room is the index held, $5,000 = 10 shares exactly; the weight's room $4,750: target 9
    assert p.targets == {("c", "SPY"): 10} and p.binding == {("c", "SPY"): "index_band"}


def test_index_a_weight_worth_less_than_a_dollar_is_still_logged():
    p = index().build([T("c", {"SPY": 0.000025})], {}, IMKT, equity=EQ)  # $0.50 of room
    assert p.targets == {("c", "SPY"): 0} and p.skipped == [Skip("c", "SPY", "index", "")]


def test_index_an_infinite_atr_counts_as_no_atr_in_the_gap_scenario():
    p = index().build([T("c", {"SPY": 1.0})], {}, {"SPY": inst(px=500.0, atr=math.inf, sector="idx")}, equity=EQ)
    assert p.targets == {("c", "SPY"): 40} and p.binding == {("c", "SPY"): "index"}
    p = index().build([T("c", {"SPY": 1.0})], {("o", "B"): 10}, {**IMKT, "B": inst(atr=math.inf)}, equity=EQ)
    assert p.targets == {("c", "SPY"): 40} and p.binding == {("c", "SPY"): "index"}


def test_index_gap_room_counts_a_one_share_position():
    m = {**IMKT, "B": inst(atr=5.0)}
    p = index(lim(max_index_pct=20, max_gap_loss_pct=2)).build([T("c", {"SPY": 1.0, "A": 1.0})], {("o", "B"): 1}, m,
                                                               equity=EQ)
    # $2,000 of gap loss less A's 50 x $10 and B's one share x $15 = $1,485: 29 shares losing $50 each
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 29} and p.binding[("c", "SPY")] == "index_gap"


def test_index_below_a_dollar_without_room_gets_no_share():
    m = {**IMKT, "SPY": inst(px=0.5, atr=0.005, sector="idx")}
    p = index(lim(max_index_pct=20, max_gross_pct=5)).build([T("c", {"SPY": 1.0, "A": 1.0})], {}, m, equity=EQ)
    assert p.targets == {("c", "A"): 50, ("c", "SPY"): 0} and p.binding[("c", "SPY")] == "index_exposure"


# ------------------------------------------------------------------ the rest of the survivors of the second part
def test_ranked_a_weight_above_one_counts_as_one():
    p = ranked().build([T("a", {"A": 1.5})], {}, {"A": inst()}, equity=EQ)
    assert p.targets == {("a", "A"): 50} and p.binding == {("a", "A"): "vol"}


def test_index_weight_above_one_asks_for_the_cap_itself_not_a_guard_cut():
    p = index().build([T("c", {"SPY": 2.0})], {}, IMKT, equity=EQ)
    assert p.targets == {("c", "SPY"): 40} and p.binding == {("c", "SPY"): "index"} and p.guarded == {}


def test_ranked_size_takes_another_sleeves_dollars_off_the_name_cap_before_any_guard():
    p = ranked().build([T("a", {"A": 1.0})], {("o", "A"): 120}, {"A": inst(atr=0.5)}, equity=EQ)
    # the name cap $15,000 less o's $12,000: 30 shares, sized so, not cut by the outer guard; the per-name cap
    # decided it, so it is labelled `name_cap` (audit 4 S-9, #1265; it was `vol` before)
    assert p.targets == {("a", "A"): 30} and p.binding == {("a", "A"): "name_cap"} and p.guarded == {}


def test_index_mode_sleeve_budget_is_a_percent_of_equity():
    m = {**IMKT, "B": inst(sector="b", atr=0.5)}
    p = index(sleeve_budget_pct=10).build([T("c", {"SPY": 1.0, "A": 1.0, "B": 1.0})], {}, m, equity=EQ)
    # everything but the index within $10,000: A 50 ($5,000), B the 50 left
    assert p.targets == {("c", "A"): 50, ("c", "B"): 50, ("c", "SPY"): 40}
    assert p.binding == {("c", "A"): "vol", ("c", "B"): "gross", ("c", "SPY"): "index"}


def test_a_position_of_zero_shares_is_no_position():
    """A sleeve of 0 shares (sold out) counts as not held: its symbol needs no price, and it is bought as new."""
    for b in (ranked(), pro()):
        p = b.build([T("a", {"A": 1.0})], {("a", "A"): 0, ("a", "GONE"): 0}, {"A": inst()}, equity=EQ)
        assert p.targets == {("a", "A"): 50} and p.binding == {("a", "A"): "vol"} and p.orders == {("a", "A"): 50}


def test_index_an_index_cap_below_one_percent_still_makes_the_index_a_name():
    p = index(lim(max_index_pct=0.5, max_names=1)).build([T("c", {"SPY": 1.0, "A": 1.0})], {}, IMKT, equity=EQ)
    assert p.targets == {("c", "SPY"): 1} and p.skipped == [Skip("c", "A", "max_names", "")]


def test_ranked_no_cash_below_a_share_of_room_is_the_cash():
    m = {"P": inst(px=0.5, atr=0.01, sector="p")}
    p = ranked(lim(max_gross_pct=10), cash_reserve=0.0).build([T("a", {"P": 1.0})], {}, m, equity=EQ, cash=0.0,
                                                              other_exposure=9_999.25)
    # $0.75 of the cap left (one share at $0.50), no cash: the cash stopped it
    assert p.targets == {} and p.skipped == [Skip("a", "P", "cash", "")]


def test_ranked_the_cap_left_is_the_cap_less_what_is_held():
    m = {"A": inst(atr=0.5), "F": inst(sector="f")}
    p = ranked(lim(max_gross_pct=10), cash_reserve=0.0).build([T("a", {"A": 1.0})], {("o", "F"): 50}, m, equity=EQ,
                                                              cash=6_000.0)
    # $10,000 less o's $5,000 = 50 shares; the $6,000 of cash would buy 60: the cap stopped it
    assert p.targets == {("a", "A"): 50} and p.binding == {("a", "A"): "gross"}


def test_ranked_a_symbol_two_rules_buy_is_one_name():
    m = {"A": inst(), "B": inst(sector="b")}
    p = ranked(lim(max_names=2)).build([T("a", {"A": 1.0}), T("b", {"A": 0.2, "B": 1.0})], {}, m, equity=EQ)
    assert p.targets == {("a", "A"): 50, ("b", "A"): 10, ("b", "B"): 50} and p.skipped == []


def test_ranked_a_name_that_fits_its_room_exactly_does_not_stop_the_buying():
    m = {"A": inst(), "C": inst(px=10.0, atr=0.2, sector="c")}
    p = ranked(lim(max_gross_pct=10)).build([T("a", {"A": 1.0, "C": 1.0})], {}, m, equity=EQ, other_exposure=4_950.0)
    # $5,050 left: A's 50 shares fit exactly, C gets 5 of the $50 left
    assert p.targets == {("a", "A"): 50, ("a", "C"): 5} and p.binding == {("a", "A"): "vol", ("a", "C"): "gross"}


def test_a_one_share_position_kept_by_a_list_without_resize_is_held():
    p = pro().build([T("a", {"A": 1.0}, resize=False)], {("a", "A"): 1}, {"A": inst()}, equity=EQ)
    assert p.targets == {("a", "A"): 1} and p.binding == {("a", "A"): "hold"} and p.orders == {}


def test_a_zero_weight_that_may_not_be_opened_is_not_logged():
    m = {"A": inst(can_open=False), "B": inst(sector="b")}
    p = pro().build([T("a", {"A": 0.0, "B": 1.0})], {}, m, equity=EQ)
    assert p.targets == {("a", "B"): 50} and p.skipped == []


def test_a_held_name_that_may_not_be_opened_is_still_resized():
    p = pro().build([T("a", {"A": 1.0})], {("a", "A"): 40}, {"A": inst(can_open=False)}, equity=EQ)
    assert p.targets == {("a", "A"): 50} and p.binding == {("a", "A"): "vol"} and p.orders == {("a", "A"): 10}


def test_a_cut_leaves_an_exit_its_exit():
    m = {"A": inst(atr=0.5), "B": inst(atr=0.5, sector="b"), "X": inst(sector="xx")}
    p = pro(lim(max_gross_pct=10)).build([T("a", {"A": 1.0, "B": 1.0})], {("a", "X"): 10}, m, equity=EQ)
    assert p.targets == {("a", "A"): 50, ("a", "B"): 50, ("a", "X"): 0}
    assert p.binding == {("a", "A"): "gross", ("a", "B"): "gross", ("a", "X"): "exit"}


def test_a_cut_of_half_a_dollar_over_the_room_is_a_cut():
    p = pro(lim(max_gross_pct=10)).build([T("a", {"A": 1.0})], {}, {"A": inst()}, equity=EQ, other_exposure=5_000.5)
    assert p.targets == {("a", "A"): 49} and p.binding == {("a", "A"): "gross"}  # $4,999.50 of room


def test_a_want_below_a_dollar_is_scaled_to_the_room_too():
    p = pro(lim(max_gross_pct=10)).build([T("a", {"P": 0.0008})], {}, {"P": PENNY}, equity=EQ,
                                         other_exposure=9_999.5)
    # $0.80 wanted, $0.50 of room: one share at $0.50
    assert p.targets == {("a", "P"): 1} and p.binding == {("a", "P"): "gross"}


def test_the_trend_filter_lets_a_position_stay_exactly_at_its_size_and_holds_one_a_cent_over():
    p = pro().build([T("a", {"A": 1.0}, index_filter=True)], {("a", "A"): 50}, {"A": inst()}, equity=EQ,
                    index_up=False)
    assert p.targets == {("a", "A"): 50} and p.binding == {("a", "A"): "vol"}  # $5,000 wanted, $5,000 held
    p = pro().build([T("a", {"A": 1.0}, index_filter=True)], {("a", "A"): 50}, {"A": inst(atr=1.9998)}, equity=EQ,
                    index_up=False)
    assert p.targets == {("a", "A"): 50} and p.binding == {("a", "A"): "trend"}  # $5,000.50 wanted


def test_the_trend_filter_buys_no_new_name():
    p = pro().build([T("a", {"A": 1.0}, index_filter=True)], {}, {"A": inst()}, equity=EQ, index_up=False)
    assert p.targets == {("a", "A"): 0} and p.skipped == [Skip("a", "A", "trend", "")]


def test_a_kept_one_share_position_of_another_rule_takes_a_name():
    p = pro(lim(max_names=1)).build([T("a", {"A": 1.0})], {("o", "F"): 1}, {"A": inst(), "F": inst(sector="f")},
                                    equity=EQ)
    assert p.targets == {("a", "A"): 0} and p.skipped == [Skip("a", "A", "max_names", "")]


def test_a_kept_position_with_an_infinite_atr_counts_the_gap_floor():
    m = {"A": inst(), "F": inst(sector="f", atr=math.inf)}
    p = pro().build([T("a", {"A": 1.0})], {("o", "F"): 10}, m, equity=EQ)
    assert p.targets == {("a", "A"): 50} and p.binding == {("a", "A"): "vol"}


def test_a_want_below_a_dollar_is_unaffordable():
    p = pro().build([T("a", {"A": 0.00016})], {}, {"A": inst()}, equity=EQ)
    assert p.skipped == [Skip("a", "A", "unaffordable", "one share $100.00 > room $0.80")]


def test_a_held_name_cut_to_nothing_is_a_sale_not_a_skip():
    p = pro(lim(max_gross_pct=10)).build([T("a", {"A": 1.0})], {("a", "A"): 10}, {"A": inst()}, equity=EQ,
                                         other_exposure=10_000.0)
    assert p.targets == {("a", "A"): 0} and p.orders == {("a", "A"): -10} and p.skipped == []


def test_max_names_ranks_held_names_by_their_listed_weight_not_an_exit():
    """R and S are both held; S by b, whose list no longer has it (an exit), and a lists S below R. R keeps the one
    slot; b's exit stays an exit."""
    m = {"R": inst(sector="r"), "S": inst(sector="s", atr=0.5)}
    cur = {("a", "R"): 50, ("b", "S"): 20}
    p = pro(lim(max_names=1)).build([T("a", {"R": 1.0, "S": 0.5}), T("b", {})], cur, m, equity=EQ)
    assert p.targets == {("a", "R"): 50, ("a", "S"): 0, ("b", "S"): 0}
    assert p.binding == {("a", "R"): "vol", ("a", "S"): "max_names", ("b", "S"): "exit"}


def test_index_band_tolerance_is_a_billionth_of_equity():
    # the index cap is $19,999.99998 at this equity; 40 held ($20,000) is within the tolerance: kept
    p = index().build([T("c", {"SPY": 0.99})], {("c", "SPY"): 40}, IMKT, equity=99_999.9999)
    assert p.targets == {("c", "SPY"): 40} and p.binding == {("c", "SPY"): "index_band"}
    # the cash room is $0.00001 short of the 10 held: kept too
    p = index(cash_reserve=1e-10, band=0.2).build([T("c", {"SPY": 0.2375})], {("c", "SPY"): 10}, IMKT, equity=EQ,
                                                   cash=0.0)
    assert p.targets == {("c", "SPY"): 10} and p.binding == {("c", "SPY"): "index_band"}


# ------------------------------------------------------------------ the last four of the second part
def test_the_trend_filter_stops_a_new_name_worth_less_than_a_share_as_the_trend():
    p = pro().build([T("a", {"A": 0.01}, index_filter=True)], {}, {"A": inst()}, equity=EQ, index_up=False)
    # $50 wanted of a $100 stock: the trend stopped it first
    assert p.targets == {("a", "A"): 0} and p.skipped == [Skip("a", "A", "trend", "")]


def test_the_gap_room_takes_the_kept_positions_gap_loss_off():
    m = {"A": inst(sector="a"), "F": inst(sector="f")}
    p = pro(lim(max_gap_loss_pct=0.5)).build([T("a", {"A": 1.0})], {("o", "F"): 10}, m, equity=EQ)
    # $500 of gap loss, o's 10 shares x $10 take $100: A's 50 shares ($10 each) are cut to 40
    assert p.targets == {("a", "A"): 40} and p.binding == {("a", "A"): "gap"}


def test_ranked_a_held_name_whose_size_is_one_share_is_resized_to_it():
    p = ranked().build([T("a", {"A": 1.0})], {("a", "A"): 3}, {"A": inst(atr=100.0)}, equity=EQ)
    assert p.targets == {("a", "A"): 1} and p.orders == {("a", "A"): -2} and p.binding == {("a", "A"): "resize"}


def test_ranked_a_purchase_a_guard_cuts_to_nothing_is_no_order():
    p = ranked().build([T("a", {"A": 1.0})], {}, {"A": inst()}, equity=EQ, budgets={"a": 0.0})
    assert p.targets == {("a", "A"): 0} and p.orders == {} and p.sequence == []
    assert p.guarded == {("a", "A"): "budget"}
