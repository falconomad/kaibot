"""M38 Q1 (#1916, decision 31): Custom runs with every safety net off, on paper (SimBroker), in the deterministic
simulation: the big book, decided by the real rule.

The 20 seeds run a saved Custom profile with everything off (`profiles.ALL_OFF`: the six switches, the five book limits
and the trend exit), which the engine reads itself at every open, in a week in which the nets would have acted
(`profiles.bad_week`). Each switch alone, on and off: tests/dst/test_dst_switches_off.py.

The small tests below give the engine a finished book (`Scenario.custom`, `world.NETS_OFF`: the book limits only),
built as the engine builds it: the level's live book
with the profile's settings on top (`gate.custom_book_limits`), against `gate.book_ceilings("custom",
profile_limits.broker_is_paper(<the broker the engine holds>))`. So the relaxed book exists only on a broker the
engine's own check proves paper: the world's venue is `SimBroker`, behind the fault layer and (in the lease weeks)
the lease's fence.

Every invariant of an ordinary seed still holds (the ledger equals the venue at each close, 7b; every order goes
through the adapter the engine holds, the world's only broker; sizes recomputed from the bars with the book's own,
custom, per-name cap, 15a/b; Stop and sell flattens, 14/14b; nothing sold or bought outside its window), plus
invariant 17 (`World._check_custom`): the book's limits are exactly the settings, field for field, checked against
CUSTOM_PAPER_CEILINGS, on a broker proven paper. No agent runs in the simulation, so no LLM output reaches a size or
a price; the sizes are the rule's and are recomputed independently (15).

Budget: `KAIBOT_DST_NETS_OFF_SEEDS` of the fixed list below (default 2; the `dst` workflow runs all 20). The list
was chosen for reach: 8 seeds where the owner presses Stop and sell, the summer, Thanksgiving, Christmas/New Year
and March clock-change weeks, kills, Mac sleeps and the watchdog. What the simulation cannot show yet: the DST books
never reach the per-name cap or the run end (the rule's k = 0.1% of equity per ATR keeps names small), so a relaxed
limit is judged structurally (17) and by the sizes (15), not by a trade that only the relaxed cap allows. #1909's
size-per-stock setting makes that scenario possible; it is added then.
"""

from __future__ import annotations

import os
from dataclasses import replace

import pytest
from profiles import ALL_OFF, saved
from scenarios import quiet_in
from world import BOOK_NAMES, NETS_OFF, STOCKS, SUMMER, World, run_scenario, run_seed

from kaibot.engine.profile_limits import broker_is_paper
from kaibot.risk.gate import BOOK_HARD_CEILINGS, CUSTOM_OFF_OK, CUSTOM_PAPER_CEILINGS, relaxed_fields

# Stop and sell is drawn in 6, 11, 27, 41, 49, 56, 66 and 73 (Scenario.from_seed on the big book)
NETS_OFF_SEEDS = (1, 6, 2, 11, 3, 27, 4, 41, 5, 49, 7, 56, 8, 66, 9, 73, 10, 12, 13, 14)
N = int(os.environ.get("KAIBOT_DST_NETS_OFF_SEEDS", "2"))


def test_nets_off_is_every_switchable_net():
    assert dict(NETS_OFF) == dict.fromkeys(CUSTOM_OFF_OK)
    assert len(NETS_OFF_SEEDS) == len(set(NETS_OFF_SEEDS)) >= 20


@pytest.mark.parametrize("seed", NETS_OFF_SEEDS[:N])
def test_the_invariants_hold_with_every_net_off_on_paper(seed):
    res = run_seed(seed, book=BOOK_NAMES, switches=saved(ALL_OFF))
    assert res.ok, res.report()
    assert res.stats["profile_sessions"] >= 1 and set(res.stats["switches_off"]) == set(ALL_OFF)


def small(**kw):
    return quiet_in(SUMMER, {SUMMER.sessions[0]: tuple(STOCKS)}, **kw)


def test_the_simulated_venue_is_proven_paper_through_its_wrappers():
    """The engine holds the venue behind the fault layer, and in the lease weeks behind the fence: the engine's own
    paper check must see SimBroker through both, or no Custom run could start on the side runs' simulator."""
    for lease in (False, True):
        w = World(small(lease=lease, custom=NETS_OFF))
        assert broker_is_paper(w.broker), type(w.broker).__name__
        assert w.rule.builder.ceilings is CUSTOM_PAPER_CEILINGS


def test_a_run_without_settings_is_todays_book():
    w = World(small())
    assert w.rule.builder.ceilings is None and relaxed_fields(w.rule.builder.limits) == []


def test_a_relaxed_book_is_refused_on_a_broker_that_is_not_paper(monkeypatch):
    import kaibot.engine.profile_limits as pl

    monkeypatch.setattr(pl, "broker_is_paper", lambda broker: False)
    with pytest.raises(ValueError, match="loosens"):
        World(small(custom=NETS_OFF))
    w = World(small(custom=(("max_name_pct", 5.0),)))  # a tighter setting needs no paper proof
    assert w.rule.builder.ceilings is BOOK_HARD_CEILINGS and w.rule.builder.limits.max_name_pct == 5.0


def test_invariant_17_sees_a_setting_the_book_did_not_take(monkeypatch):
    """Teeth: a book that dropped the run-end setting (the level's line instead) is a violation of 17b."""
    import kaibot.risk.gate as gate

    real = gate.custom_book_limits
    monkeypatch.setattr(gate, "custom_book_limits",
                        lambda base, settings, ceil: real(base, {k: v for k, v in settings.items()
                                                                 if k != "run_end_pct"}, ceil))
    res = run_scenario(small(custom=NETS_OFF))
    assert not res.ok and any("invariant 17b" in v and "run_drawdown_end_pct" in v for v in res.violations)


def test_invariant_17_sees_a_book_checked_against_the_hard_set(monkeypatch):
    from kaibot.engine import daily_engine, live_daily, profile_rules

    real = daily_engine.live_builder
    # everywhere a book is built: `rules_for`, a Custom profile's rules, and world.py's (by live_daily's re-export)
    for module in (daily_engine, profile_rules, live_daily):
        monkeypatch.setattr(module, "live_builder", lambda rule, lim, ceilings=None: replace(
            real(rule, lim, ceilings), ceilings=None) if ceilings is not None else real(rule, lim))
    res = run_scenario(small(custom=(("max_name_pct", 5.0),)))  # tighter: valid under either set
    assert not res.ok and any("invariant 17a" in v for v in res.violations)
