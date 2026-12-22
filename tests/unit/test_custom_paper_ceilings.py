"""M38 B3 (#1907, decision 31 G4): Custom may relax or switch off the hard limits, on paper only.

Tests first (CLAUDE.md: risk/gate.py and sizing). Properties:
- `HARD_CEILINGS` and `BOOK_HARD_CEILINGS` are unchanged, field for field (the values of 13/23 Nov 2026);
- `CUSTOM_PAPER_CEILINGS` is a separate set, never tighter than the hard book ceilings, still long only with no
  leverage (gross and overnight at most 100%);
- `book_ceilings(kind, paper)` gives the relaxed set only for kind "custom" AND paper exactly True; every other
  combination gives BOOK_HARD_CEILINGS;
- `custom_book_limits(base, settings, ceil)`: a Custom profile's numbers on the level's live book; absent keeps the
  base, null ("off") is the ceiling (the cash floor: the floor); refused (ValueError), never clamped, past `ceil`, so
  the same settings against BOOK_HARD_CEILINGS (any run that is not Custom on paper) are refused when they relax;
- `relaxed_fields` names every field past the hard book ceilings (session_start lists them);
- the engine's paper check: a relaxed book is refused on any broker that is not provably paper (a fake adapter with
  another base URL; no live URL appears in the code);
- `live_limits` / `rules_for` with no profile give exactly today's limits (profiles 1-3: diff zero)."""

from __future__ import annotations

from dataclasses import asdict, fields, replace

import pytest
from hypothesis import given
from hypothesis import strategies as st

from kaibot.engine.config import PAPER_TRADING_URL
from kaibot.engine.profile_limits import broker_is_paper, relaxed_refusal
from kaibot.risk.gate import (
    BOOK_FLOORS,
    BOOK_HARD_CEILINGS,
    CUSTOM_BOOK_KEYS,
    CUSTOM_PAPER_CEILINGS,
    HARD_CEILINGS,
    BookLimits,
    RiskPolicy,
    book_ceilings,
    custom_book_limits,
    relaxed_fields,
    validate_book,
)

HARD_2026_11 = RiskPolicy(risk_per_trade_pct=1.0, max_position_pct=20, max_open_risk_pct=3.0, max_daily_loss_pct=3.0,
                          max_positions=8, max_entries_per_day=30, run_drawdown_end_pct=12.0, max_quote_age_s=5.0)
BOOK_2026_11 = BookLimits(atr_risk_pct=0.25, max_name_pct=20, max_gross_pct=100.0, max_overnight_pct=100.0,
                          max_sector_pct=40.0, max_names=30, min_cash_pct=1.0, max_gap_loss_pct=15.0,
                          run_drawdown_end_pct=27.0, max_index_pct=27.0)
BALANCED = BookLimits(atr_risk_pct=0.1, max_name_pct=15.0, max_gross_pct=60.0, max_overnight_pct=60.0,
                      max_sector_pct=40.0, max_names=30, min_cash_pct=1.0, max_gap_loss_pct=15.0,
                      run_drawdown_end_pct=21.0, max_index_pct=0.0)


def test_the_hard_ceilings_are_unchanged():
    assert HARD_CEILINGS == HARD_2026_11
    assert BOOK_HARD_CEILINGS == BOOK_2026_11


def test_custom_ceilings_are_separate_never_tighter_and_long_only():
    assert CUSTOM_PAPER_CEILINGS is not BOOK_HARD_CEILINGS
    for f in fields(BookLimits):
        c, h = getattr(CUSTOM_PAPER_CEILINGS, f.name), getattr(BOOK_HARD_CEILINGS, f.name)
        assert (c <= h) if f.name in BOOK_FLOORS else (c >= h), f.name
    assert CUSTOM_PAPER_CEILINGS.max_gross_pct == 100.0 and CUSTOM_PAPER_CEILINGS.max_overnight_pct == 100.0
    validate_book(BOOK_HARD_CEILINGS, CUSTOM_PAPER_CEILINGS)  # every hard-valid book is custom-valid


@given(kind=st.one_of(st.none(), st.sampled_from(["default", "guided", "flexible", "custom", "Custom", ""])),
       paper=st.one_of(st.booleans(), st.none(), st.integers(), st.just("true")))
def test_book_ceilings_relax_only_for_custom_on_paper(kind, paper):
    got = book_ceilings(kind, paper)
    if kind == "custom" and paper is True:
        assert got is CUSTOM_PAPER_CEILINGS
    else:
        assert got is BOOK_HARD_CEILINGS


def test_absent_keeps_the_base_and_off_is_the_ceiling():
    assert custom_book_limits(BALANCED, {}, CUSTOM_PAPER_CEILINGS) == BALANCED
    off = custom_book_limits(BALANCED, {k: None for k in ("max_name_pct", "max_sector_pct", "min_cash_pct",
                                                          "max_gap_loss_pct", "run_end_pct")}, CUSTOM_PAPER_CEILINGS)
    assert off.max_name_pct == 100 and off.max_sector_pct == 100 and off.max_gap_loss_pct == 100
    assert off.min_cash_pct == 0 and off.run_drawdown_end_pct == 100
    assert relaxed_fields(off) == ["max_name_pct", "max_sector_pct", "min_cash_pct", "max_gap_loss_pct",
                                   "run_drawdown_end_pct"]
    lim = custom_book_limits(BALANCED, {"max_exposure_pct": 90, "max_names": 45, "max_name_pct": 5},
                             CUSTOM_PAPER_CEILINGS)
    assert (lim.max_gross_pct, lim.max_overnight_pct, lim.max_names, lim.max_name_pct) == (90, 90, 45, 5)
    assert relaxed_fields(lim) == ["max_names"]
    assert relaxed_fields(BALANCED) == [] and relaxed_fields(BOOK_HARD_CEILINGS) == []


@pytest.mark.parametrize("settings", [{"max_name_pct": None}, {"max_name_pct": 50}, {"run_end_pct": None},
                                      {"min_cash_pct": None}, {"max_sector_pct": 60}, {"max_names": 45}])
def test_relaxing_settings_are_refused_against_the_hard_ceilings(settings):
    """Custom on a broker that is not paper, or any other kind: the hard ceilings, as today."""
    with pytest.raises(ValueError, match="loosens"):
        custom_book_limits(BALANCED, settings, BOOK_HARD_CEILINGS)
    custom_book_limits(BALANCED, settings, CUSTOM_PAPER_CEILINGS)  # the same on Custom paper is allowed


@pytest.mark.parametrize("settings", [{"colour": 1}, {"max_name_pct": "5"}, {"max_name_pct": True},
                                      {"max_names": 2.5}, {"max_name_pct": -1}, {"max_name_pct": float("nan")},
                                      {"max_exposure_pct": None}, {"max_names": None}, {"atr_risk_pct": 0.5},
                                      {"max_name_pct": 101}])
def test_bad_settings_are_refused_never_clamped(settings):
    with pytest.raises(ValueError):
        custom_book_limits(BALANCED, settings, CUSTOM_PAPER_CEILINGS)


@given(st.dictionaries(st.sampled_from(sorted(CUSTOM_BOOK_KEYS)),
                       st.one_of(st.none(), st.floats(min_value=0, max_value=100, allow_nan=False)), max_size=8))
def test_whatever_is_accepted_is_within_the_ceiling_it_was_checked_against(settings):
    for ceil in (BOOK_HARD_CEILINGS, CUSTOM_PAPER_CEILINGS):
        try:
            lim = custom_book_limits(BALANCED, settings, ceil)
        except ValueError:
            continue
        validate_book(lim, ceil)
        if ceil is BOOK_HARD_CEILINGS:
            assert relaxed_fields(lim) == []


class _Adapter:
    def __init__(self, base):
        self.base = base


def test_paper_is_proven_or_refused():
    from kaibot.broker.sim import SimBroker

    assert broker_is_paper(_Adapter(PAPER_TRADING_URL))
    assert not broker_is_paper(_Adapter("https://broker.example.invalid"))
    assert not broker_is_paper(_Adapter(None)) and not broker_is_paper(object())
    assert broker_is_paper(SimBroker.__new__(SimBroker))
    relaxed = replace(BALANCED, max_name_pct=60.0)
    assert relaxed_refusal(BALANCED, _Adapter("https://broker.example.invalid")) is None  # nothing relaxed
    assert relaxed_refusal(relaxed, _Adapter(PAPER_TRADING_URL)) is None
    why = relaxed_refusal(relaxed, _Adapter("https://broker.example.invalid"))
    assert why is not None and "paper" in why and "max_name_pct" in why


def test_the_builder_takes_only_the_two_named_ceiling_sets():
    from kaibot.risk.portfolio import PortfolioBuilder

    relaxed = replace(BALANCED, max_name_pct=60.0)
    with pytest.raises(ValueError, match="loosens"):
        PortfolioBuilder(relaxed, k=0.001)  # default: the hard ceilings, as before
    assert PortfolioBuilder(relaxed, k=0.001, ceilings=CUSTOM_PAPER_CEILINGS).limits == relaxed
    with pytest.raises(ValueError, match="ceilings"):
        PortfolioBuilder(BALANCED, k=0.001, ceilings=replace(CUSTOM_PAPER_CEILINGS, max_name_pct=99.0))
    assert PortfolioBuilder(BALANCED, k=0.001, ceilings=BOOK_HARD_CEILINGS).limits == BALANCED


def test_rules_for_without_a_profile_is_todays_book():
    from kaibot.engine.live_daily import rules_for
    from kaibot.risk.profiles import load_profiles

    pols = load_profiles()
    for level, pol in pols.items():
        names = ("trend_momentum",)
        today = [asdict(r.builder.limits) for r in rules_for(names, pol, level)]
        same = [asdict(r.builder.limits) for r in rules_for(names, pol, level, custom=None, paper=True)]
        assert today == same
        relaxed = rules_for(names, pol, level, custom={"max_name_pct": None}, paper=True)
        assert relaxed[0].builder.limits.max_name_pct == 100
        with pytest.raises(ValueError, match="loosens"):
            rules_for(names, pol, level, custom={"max_name_pct": None}, paper=False)
