"""M12 ticket 3.2 (#464): the deterministic simulation with injected faults (world.py), its seed budget, the
regression seeds, and the proof that it has teeth.

Budget. `KAIBOT_DST_SEEDS` seeds from `KAIBOT_DST_FIRST` on (default 3 from seed 1: what the ordinary test run pays,
a few seconds each); the `dst` workflow runs 200 on every pull request, and its nightly job runs fresh seeds for a
fixed time (soak.py) and opens an issue with the failing seed. Every seed in regression_seeds.txt always runs.

A failure prints the seed, the scenario, the violations and the end of the trace. Run it again with
`PYTHONHASHSEED=0 PYTHONPATH=src python tests/dst/run_seed.py <seed> --trace`.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
import reach
from profiles import ALL_OFF, saved
from scenarios import FINDINGS, quiet
from world import BOOK_NAMES, D0, D1, D2, KNOWN, WEEKS, Outage, Scenario, et, run_scenario, run_seed

from kaibot.broker.faulty import Forced

# Audit 6 (E36-2 #1539, E36-7 #1544): many of these worlds rest a fail-safe stop on the live rule, which the
# fail-safes no longer place (and the engine now cancels at its next sync): they run in the world they were written
# for (tests/conftest.py `failsafes_before_audit6`); the new behaviour: tests/test_audit6_e36_2_e36_7_failsafe_rule.py
pytestmark = pytest.mark.usefixtures("failsafes_before_audit6")

SEEDS = int(os.environ.get("KAIBOT_DST_SEEDS", "3"))
FIRST = int(os.environ.get("KAIBOT_DST_FIRST", "1"))
ENGINES = {"intraday": False, "book_loop": True}  # the engine build: Engine(intraday=...) as run_seed.py names it


def regression_seeds(text: str) -> list[tuple]:
    """Audit 3, T-4 (#859): each line of regression_seeds.txt is `seed week engine  # why`, and the seed runs in
    exactly that week on exactly that engine build: the ones it failed in. (Before, every seed ran in the summer
    week on the retired intraday engine, where six of #822's nine pass unfixed.) A line without both is refused:
    the file cannot silently fall back to a week the seed never failed in. Audit 3, T-5 (#860): a fourth word
    `liveness` runs the seed in the liveness mode (test_dst_liveness.py), `book` on the big book (#862,
    test_dst_big_book.py: the real rule decides it), `scripted_book` on the big book's scripted plan (a seed found
    before the real rule decided it), `wide` on the big book over the full index (#849; soak 7 Dec: seed 797652350
    passes on the plain big book, unfixed too), `nets_off` on the big book as a Custom run with every safety net
    off on paper (M38 Q1 #1916, profiles.ALL_OFF: the engine reads them from its profile), `store` on a real daily
    store the night job fills (audit 8 T8-1, nightstore.py), as the soak's report gives it."""
    weeks = {w.name for w in WEEKS}
    out = []
    for n, line in enumerate(text.splitlines(), 1):
        body = line.split("#")[0].split()
        if not body:
            continue
        if len(body) not in (3, 4) or not body[0].isdigit() or body[1] not in weeks or body[2] not in ENGINES \
                or body[3:] not in ([], ["liveness"], ["book"], ["scripted_book"], ["wide"], ["nets_off"],
                                    ["store"]):
            raise ValueError(f"regression_seeds.txt line {n}: {line.strip()!r} is not `seed week engine` (week one "
                             f"of {sorted(weeks)}, engine one of {sorted(ENGINES)}; `liveness`, `book`, "
                             "`scripted_book`, `wide`, `nets_off`, `store` or nothing)")
        out.append((int(body[0]), body[1], body[2], *body[3:]))
    return out


REGRESSION = regression_seeds((Path(__file__).parent / "regression_seeds.txt").read_text())


@pytest.mark.parametrize("seed", range(FIRST, FIRST + SEEDS))
def test_the_invariants_hold_under_seed(seed):
    res = run_seed(seed)
    reach.note(f"seed-{seed}", res)  # audit 3 T-9 (#865): what the seed reached
    assert res.ok, res.report()


@pytest.mark.parametrize("line", REGRESSION, ids=["-".join(map(str, x)) for x in REGRESSION])
def test_a_seed_that_once_failed_still_passes(line):
    # in the week and on the engine build it failed in, as the line says (#859), in its mode (#860)
    seed, week, engine, *mode = line
    res = run_seed(seed, week=next(w for w in WEEKS if w.name == week), book_loop=ENGINES[engine],
                   liveness=mode == ["liveness"],
                   book=BOOK_NAMES if mode in (["book"], ["scripted_book"], ["wide"], ["nets_off"]) else 0,
                   wide=mode == ["wide"], rule="scripted" if mode == ["scripted_book"] else None,
                   switches=saved(ALL_OFF) if mode == ["nets_off"] else (), store=mode == ["store"])
    assert res.ok, res.report()


def test_a_regression_line_needs_its_week_and_engine():
    assert regression_seeds("796779069 thanksgiving book_loop  # why\n# a comment\n") == [
        (796779069, "thanksgiving", "book_loop")]
    assert regression_seeds("28 october_gap book_loop liveness  # why") == [(28, "october_gap", "book_loop",
                                                                             "liveness")]
    assert regression_seeds("797652350 christmas_no_calendar book_loop wide  # why") == [
        (797652350, "christmas_no_calendar", "book_loop", "wide")]
    assert regression_seeds("6 summer book_loop nets_off  # why") == [(6, "summer", "book_loop", "nets_off")]
    assert regression_seeds("7 summer book_loop store  # why") == [(7, "summer", "book_loop", "store")]
    for bad in ("796779069  # no week", "796779069 thanksgiving  # no engine", "796779069 summer live  # engine?",
                "796779069 winter intraday", "x summer intraday", "28 october_gap book_loop safety"):
        with pytest.raises(ValueError, match="is not `seed week engine`"):
            regression_seeds(bad)


def test_the_same_seed_gives_the_same_run():
    """Reproducibility is what makes a failing seed worth anything: twice the same seed, the same trace, line for
    line (run_seed.py pins PYTHONHASHSEED as well; the fault draws do not depend on call order either way)."""
    a, b = run_seed(7), run_seed(7)
    assert a.trace == b.trace and a.stats == b.stats
    assert len(a.trace) > 10


def test_a_quiet_run_decides_sends_fills_and_holds():
    """The scenario without a single fault, as a story: the decision for D1 (taken late: the run starts after D0's
    close), the send in D1's window, the fill a minute later, nothing more to do on D2 and D3."""
    res = run_scenario(quiet({D1: ("B",)}))
    assert res.ok, res.report()
    story = [t.split(" ", 4)[4] for t in res.trace if " journal " in t]
    kinds = [s.split(" ")[0] for s in story]
    assert kinds.count("md_decision") == 4 and kinds.count("fill") == 1 and kinds.count("om_intent") == 1
    assert kinds.index("md_decision") < kinds.index("md_send") < kinds.index("om_intent") < kinds.index("fill")
    assert res.stats["kills"] == 0 and res.stats["faults"] == 0 and res.stats["tick_errors"] == 0


def test_the_generator_reaches_every_kind_of_scenario():
    """Jepsen's second lesson: a generator that is accidentally regular leaves paths unreached. Over 400 seeds
    every ingredient turns up, alone and together (cheap: no scenario is run)."""
    seen = {"flatten": 0, "watchdog": 0, "kill": 0, "pause": 0, "late_view": 0, "no_decision_day": 0, "sell_all": 0,
            "no_faults": 0, "missed_window": 0, "overnight": 0, "kill_and_watchdog": 0}
    for seed in range(1, 401):
        s = Scenario.from_seed(seed)
        seen["flatten"] += s.flatten is not None
        seen["watchdog"] += s.watchdog
        seen["kill"] += any(o.kill for o in s.outages)
        seen["pause"] += any(not o.kill for o in s.outages)
        seen["late_view"] += any(s.ready[ev] > et(ev, "23:00") for ev in list(s.ready)[:3])
        seen["no_decision_day"] += s.plan[s.week.sessions[1]] is None
        seen["sell_all"] += any(p == () for p in s.plan.values())
        seen["no_faults"] += s.profile.hold == 0
        seen["missed_window"] += any(o.kill and 20 <= o.down <= 60 for o in s.outages)
        seen["overnight"] += any(o.down >= 400 for o in s.outages)
        seen["kill_and_watchdog"] += s.watchdog and any(o.kill for o in s.outages)
    assert all(n >= 15 for n in seen.values()), seen


# ---------------------------------------------------------------- teeth: the M9 findings, fixed and planted again
@pytest.mark.parametrize("name", sorted(FINDINGS))
def test_the_engine_as_it_is_passes_the_scenario_of_a_fixed_finding(name):
    scenario, _plant, _word = FINDINGS[name]
    res = run_scenario(scenario)
    assert res.ok, res.report()


@pytest.mark.parametrize("name", sorted(FINDINGS))
def test_the_simulation_finds_the_finding_when_its_fix_is_taken_away(name, monkeypatch):
    """The proof the ticket asks for: the same scenario, the same invariants, and the fix patched out."""
    scenario, plant, word = FINDINGS[name]
    plant(monkeypatch)
    res = run_scenario(scenario)
    assert not res.ok, f"the planted bug ({plant.__name__}) went unnoticed\n{res.report()}"
    assert any(word in v for v in res.violations), res.report()


def test_a_run_that_never_leaves_scheduled_is_a_violation(monkeypatch):
    """#577: the oracle expects no decision from a scheduled run, so it checks the engine's word: a run started
    after D0's close that is still scheduled in D1's session (the planted bug: it never starts) is a violation,
    not a run with nothing to decide."""
    from kaibot.engine.core import Engine

    set_status = Engine._set_run_status
    monkeypatch.setattr(Engine, "_set_run_status",
                        lambda self, status, reason=None: None if status == "running" else set_status(self, status,
                                                                                                       reason))
    res = run_scenario(quiet({D1: ("B",)}))
    assert not res.ok
    assert any(f"still scheduled in the session of {D1}" in v for v in res.violations), res.report()


def test_a_lost_order_the_open_orders_list_shows_is_adopted_not_sent_again():
    """M9 1.11 at work: the lookup by client order id misses for minutes, the open-orders read finds the order."""
    scenario, _, _ = FINDINGS["lost order sent again"]
    res = run_scenario(scenario)
    assert res.ok, res.report()
    states = [t for t in res.trace if "om_state" in t and "-B-" in t]
    assert any("state=unknown" in t for t in states) and not any("lost" in t for t in states)


# ---------------------------------------------------------------- engine defects the simulation found (KNOWN)
def test_flatten_and_stop_sells_a_filled_buy_whose_activity_has_not_arrived():
    """#533: the buy filled at 15:51, its activity arrives at 16:21; the owner presses "Flatten and stop" at 15:53.
    The command waits for the booking (the venue holds the shares, the ledger does not yet), the sale goes out at
    the next open, and only then does the run end."""
    res = run_scenario(quiet({D1: ("B",)}, flatten=et(D1, "15:53"), heal=D2,
                             forced=(Forced("fill_dropped", "|B|buy", 30),)))
    assert res.ok, res.report()


def test_flatten_and_stop_waits_for_a_buy_whose_cancel_was_lost():
    """#533 (second case): the buy is still working when the owner presses "Flatten and stop" and the cancel never
    arrives. The command waits while the order is open (the cancel is sent again by the sync), books its fill, and
    sells it."""
    res = run_scenario(quiet({D1: ("B",)}, flatten=et(D1, "15:52"), heal=D2,
                             forced=(Forced("hold", "|B|buy", 5), Forced("cancel_lost", "", 1))))
    assert res.ok, res.report()


def test_flatten_and_stop_waits_for_an_order_called_lost_that_fills_later():
    """QA-Ops on #544 with #535: the buy is called lost at 15:52, the owner presses "Flatten and stop" at 15:53, the
    venue fills the order at 15:54. The command waits while the lost order's day lasts; the fill is adopted and
    booked (#535) and sold at the next open, and only then does the run end."""
    res = run_scenario(quiet({D1: ("B",)}, heal=D2, flatten=et(D1, "15:53"),
                             forced=(Forced("submit_timeout_accepted", "|B|buy"), Forced("lookup_lag", "|B|buy", 12),
                                     Forced("listing_lag", "|B|buy"), Forced("hold", "|B|buy", 4))))
    assert res.ok, res.report()


def test_an_order_called_lost_that_fills_later_is_booked():
    """#535: the venue's lookups lag the order for minutes, it is called lost at 15:52 and fills at 15:54. The fill
    is looked up by its venue order id, carries the lost record's client order id, and is booked to it."""
    res = run_scenario(quiet({D1: ("B",)}, heal=D2,
                             forced=(Forced("submit_timeout_accepted", "|B|buy"), Forced("lookup_lag", "|B|buy", 12),
                                     Forced("listing_lag", "|B|buy"), Forced("hold", "|B|buy", 4))))
    assert res.ok, res.report()


# The sale's activity is hidden 600 minutes: past the end of its New York day. (Audit 3, #822: within its own day
# LiveDaily._sync now reads the activities every minute while a finished order's fill is unbooked, which books a
# 300-minute delay even after the run has ended; the wait below is what covers a fill that comes the next day.)
LATE_SALE_FLATTEN = quiet({D1: ("B",), D2: ()}, flatten=et(D2, "15:56"),
                          forced=(Forced("fill_dropped", "|B|sell", 600),))


def test_flatten_and_stop_waits_for_a_sale_whose_activity_is_late():
    """#591 (seed 796524965): D2's decision wants nothing, so B is sold at 15:50; the sale fills at once and its
    activity is hidden for 300 minutes (here 600, past its day). The owner presses "Flatten and stop" at 15:56. The
    venue holds no B, so the run used to end there, and with it every sync: the sale was never booked (the ledger
    kept 23 shares and missed the proceeds). The command now waits for the booking, as it does for an unbooked buy
    (#533)."""
    res = run_scenario(LATE_SALE_FLATTEN)
    assert res.ok, res.report()


def test_flatten_and_stop_ends_the_run_too_early_without_the_wait_for_a_late_sale(monkeypatch):
    """#591's teeth: the same scenario with the wait taken away breaks the ledger-equals-venue invariant."""
    from kaibot.engine.core import Engine

    monkeypatch.setattr(Engine, "_om_unbooked_sale", lambda self: False)
    res = run_scenario(LATE_SALE_FLATTEN)
    assert not res.ok
    assert any("executions are not booked" in v for v in res.violations), res.report()


def test_a_late_decision_journalled_then_killed_is_still_expected():
    """#591 (seeds 796432438, 796432719, 796525694; the oracle's own mistake): the run starts after D0's close, so
    D1's decision is the late one at 09:31, and the engine is killed right after journalling it, back after the
    close. The oracle waited LATE_EVERY into the session before it counted a chance to decide, so it expected
    nothing, while the engine sends the journalled decision late on D2 (M9 1.4) and holds B. A decision the engine
    journalled now counts as taken, and the run must end holding it."""
    res = run_scenario(quiet({D1: ("B",)}, outages=(Outage(et(D0, "17:00"), 400, effects=1, orders_only=True,
                                                           after=True),)))
    assert res.ok, res.report()
    assert any("killed at after journal.md_decision" in t for t in res.trace), res.report()
    assert any("late_of=" + D1 in t for t in res.trace), res.report()


def test_a_buy_booked_a_day_late_is_sold_by_the_decision_taken_meanwhile():
    """QA-Ops on #537, fixed by audit 2, 5.13 (#529, seed 190's case). B is bought at D1's close and its activity is
    hidden for 1500 minutes (past D2's window); D2's decision wants nothing. D2 is planned from the ledger, which
    has no B yet, and D3 is no decision day: the decision in force (D2's) now sells the late-booked B on D3."""
    res = run_scenario(quiet({D1: ("B",), D2: ()}, forced=(Forced("fill_dropped", "|B|buy", 1500),)))
    assert res.ok, res.report()
    sells = [t for t in res.trace if " om_intent " in t and "side=sell" in t and "-B-" in t]
    assert len(sells) == 1 and "20260805" in sells[0], res.report()


def test_without_the_sale_of_a_late_booked_buy_the_book_keeps_it(monkeypatch):
    """The teeth of 5.13: the same scenario with `_booked_late` taken away ends holding B (the #529 defect)."""
    from kaibot.engine import live_daily as ld

    monkeypatch.setattr(ld.LiveDaily, "_booked_late", lambda self, rule, session, rid, held: {})
    res = run_scenario(quiet({D1: ("B",), D2: ()}, forced=(Forced("fill_dropped", "|B|buy", 1500),)))
    assert any("the book holds ('B',)" in v for v in res.violations), res.report()


def test_a_buy_booked_late_that_the_decision_wants_is_kept():
    """The other side: D2's decision wants B too (it is in its target list), so the late booking is not sold."""
    res = run_scenario(quiet({D1: ("B",), D2: ("B",)}, forced=(Forced("fill_dropped", "|B|buy", 1500),)))
    assert res.ok, res.report()
    assert not any(" om_intent " in t and "side=sell" in t for t in res.trace), res.report()


WATCHDOG_529 = quiet({D1: ("B",), D2: ("C",)}, watchdog=True, outages=(Outage(et(D2, "15:58"), 2, kill=False),),
                     forced=(Forced("fill_dropped", "|B|buy", 1500),))


def test_a_watchdog_flatten_of_unbooked_shares_is_booked_against_the_late_buy():
    """Audit 2, 5.13 (#693): #529's watchdog half (seed 172 with the fault drawn). B's buy fills at D1's close and
    its activity is hidden for 1500 minutes; the engine pauses over D2's close, and the watchdog closes the venue's
    B, which the ledger does not have yet. On D3 the buy is booked, and the watchdog's sale (its close record names
    the order) is booked against it: the ledger and the venue agree, with no owner, and nothing is sold twice."""
    assert 529 not in KNOWN
    res = run_scenario(WATCHDOG_529)
    assert res.ok, res.report()
    booked = [t for t in res.trace if " fill " in t and "side=sell" in t]
    assert len(booked) == 1 and "qty=23.0" in booked[0] and "coid=" not in booked[0], res.report()
    assert not any(" om_intent " in t and "side=sell" in t and "-B-" in t for t in res.trace), res.report()


def test_without_the_close_record_the_watchdog_sale_waits_for_the_owner(monkeypatch):
    """The teeth: the same scenario without the watchdog's close record ends with the #529 difference."""
    from kaibot.engine import watchdog as wd

    monkeypatch.setattr(wd.Watchdog, "_note_close", lambda self, symbol, o: None)
    res = run_scenario(WATCHDOG_529)
    assert any("foreign_fill" in v for v in res.violations), res.report()


def test_the_hunt_counts_a_seed_only_against_its_baseline_and_the_plants_word():
    """#859 (audit 3, T-4): on 27 Nov "lost cancel" was "found" at seed 796778659, which fails with no plant at all.
    A seed counts for a plant only when it passes unplanted and breaks an invariant in the plant's own words."""
    from soak import hunt_verdict

    word = "the book holds ('B',)"
    assert hunt_verdict(True, False, [f"at the end {word}; the latest decision wanted ()"], word) == "found"
    assert hunt_verdict(False, False, [f"at the end {word}"], word) == "baseline"  # fails anyway: proves nothing
    assert hunt_verdict(True, False, ["invariant 11: the decision ... was not sent"], word) == "missed"  # not its word
    assert hunt_verdict(True, True, [], word) == "missed"
