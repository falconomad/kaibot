"""Audit 8, T8-1: the simulation runs the parts that can stop the weekly decision, on nights as they are.

A seed in the store mode reads its daily view through the live chain (`StoreLoader` with the fetch-complete marker, the
revision hold, the integrity gate and the full-index boundary; the daily entry checks with the universe guard; the
corporate-action guard) from a store that scripts/fetch_daily.py itself fills every night (nightstore.py). Invariant
17: a decision is missing only after a drawn data fault, and never without a reported reason.

The teeth: the fault of 22 Dec 2026 (the revision hold counted the vendor's nightly settling of volumes, limit 20,
an ordinary night has about 500), and one break in each other part of the chain, are found."""

from __future__ import annotations

import numpy as np
import pytest
import soak
from nightstore import DATED_NAMES, KINDS, PLAIN_NAMES, REASONS, SETTLING
from scenarios import quiet
from world import D0, D1, D2, D3, Scenario, World, run_seed

from kaibot.engine import live_daily as ld
from kaibot.ingest import daily_bars as db
from kaibot.ingest import daily_integrity, data_alarms, entry_checks, universe_guard

PLAN = {D1: ("B",), D2: ("B", "C")}


def _world(*kinds, root=None, **kw) -> World:
    detail = {"late": "09:40", "revised": "11:05"}
    nights = [k if isinstance(k, tuple) else (k, detail.get(k)) for k in (*kinds, *("normal",) * 3)][:3]
    return World(quiet(kw.pop("plan", PLAN), book_loop=True,
                       store=tuple((ev, *n) for ev, n in zip((D0, D1, D2), nights, strict=True)), **kw), root)


def _decided(w: World) -> dict[str, str]:
    """fill session -> when its decision was taken (New York), from the trace."""
    return {t.split("fill_session=")[1][:10]: t[:11] for t in w.trace if " md_decision " in t and "not a dec" not in t}


def test_ordinary_nights_let_every_decision_through(tmp_path):
    w = _world(root=tmp_path / "w")
    res = w.run()
    assert res.ok, res.report()
    n = w.nights
    assert list(_decided(w)) == [D1, D2]
    assert [code for _, code, _ in n.runs] == [0, 0, 0, 0]  # the night before the run and three nights, once each
    # they are ordinary nights: hundreds of settled values each, every one recorded, none counted
    rows = db.read_revisions(n.store)
    assert 0.9 * 3 * SETTLING <= len(rows) <= 3 * SETTLING and {r["field"] for r in rows} == {"v", "vw"}
    assert data_alarms.active_hold(n.store) is None
    # and the engine runs what the live process runs
    d = w.eng.daily if w.eng is not None else None
    assert isinstance(d.load, ld.StoreLoader) and d.load.wide
    assert isinstance(d.entry_checks, entry_checks.DailyEntryChecks) and "universe_stale" in d.entry_checks.blocking
    assert type(d.ca).__name__ == "CorporateActionGuard" and d.entry_checks.universe["current"] > 100


def test_a_lagging_member_late_prices_and_a_confirmed_hold_delay_the_decision_and_say_so():
    w = _world("lagging", "late", "revised", plan={**PLAN, D3: ("C",)})
    res = w.run()
    assert res.ok, res.report()
    when = _decided(w)
    assert when[D2] > "08-04 09:45" and when[D3] > "08-05 11:10", when  # after the vendor's and the owner's answer
    assert w.nights.said(D1) and w.nights.said(D2)
    assert any("the owner confirms" in t for t in res.trace)


def test_a_hold_nobody_confirms_stops_the_week_and_the_engine_says_so():
    w = _world(("revised", "17:30"), ("normal", None))
    w.nights.confirm.clear()
    res = w.run()
    assert res.ok, res.report()  # a real reason, reported on every day: no violation
    assert not _decided(w) and w.nights.said(D0) and w.nights.said(D1)


def _silent(mp) -> None:
    """The engine does not decide and says it nowhere (every event that could give the reason)."""
    real = World.boot

    def boot(self):
        real(self)
        event = self.eng.daily.event
        self.eng.daily.event = lambda kind, body: None if kind in REASONS else event(kind, body)

    mp.setattr(World, "boot", boot)


def test_a_week_without_a_decision_and_without_a_word_fails(monkeypatch):
    _silent(monkeypatch)
    w = _world(("revised", "17:30"))
    w.nights.confirm.clear()
    res = w.run()
    assert any("invariant 17" in v and "no reason was reported" in v for v in res.violations), res.report()


# ---------------------------------------------------------------- the teeth: one break in each part of the chain
def _hold_of_22_dec(mp) -> None:
    mp.setattr(db, "routine_revision", lambda change, since: False)  # every changed value counts, limit 20


def _gate_too_tight(mp) -> None:
    real = daily_integrity.StoreGate.__call__

    def call(self, start, k, symbols, stocks):
        v = real(self, start, k, symbols, stocks)
        v.block = "more than 0% of the stocks failed"
        return v

    mp.setattr(daily_integrity.StoreGate, "__call__", call)


def _coverage_too_tight(mp) -> None:
    mp.setattr(ld.StoreLoader, "MIN_COVERAGE", 1.01)


def _universe_too_tight(mp) -> None:
    mp.setattr(universe_guard, "allowed_missing", lambda current: -1)


def _deadline_too_early(mp) -> None:
    """The entry check expects the bars of a session that has not ended."""
    from datetime import timedelta

    real = entry_checks.expected_session
    mp.setattr(entry_checks, "expected_session", lambda now, prev: real(now, prev) + timedelta(days=1))


BREAKS = {"hold_of_22_dec": _hold_of_22_dec, "gate": _gate_too_tight, "coverage": _coverage_too_tight,
          "universe": _universe_too_tight, "deadline": _deadline_too_early}


@pytest.mark.parametrize("name", BREAKS)
def test_a_check_that_stops_an_ordinary_night_is_found(name, monkeypatch):
    BREAKS[name](monkeypatch)
    res = _world().run()
    assert any("invariant 17" in v for v in res.violations), res.report()


def test_the_seeds_find_the_fault_of_22_dec(monkeypatch):
    _hold_of_22_dec(monkeypatch)
    assert any("invariant 17" in v and "HELD" in v for v in run_seed(4, store=True).violations)


# ---------------------------------------------------------------- the draw and the seeds
@pytest.mark.parametrize("seed", [2, 5, 7])
def test_a_seed_on_the_real_store_holds(seed):
    res = run_seed(seed, store=True)
    assert res.ok, res.report()
    assert "--store" in res.report() and " store " in res.report()


def test_the_nights_are_their_own_draw_and_the_soak_runs_them():
    kinds = [k for s in range(200) for _, k, _ in Scenario.from_seed(s, store=True).store]
    assert set(kinds) == set(KINDS) and kinds.count("normal") > len(kinds) / 2
    a, b = Scenario.from_seed(3), Scenario.from_seed(3, store=True)
    assert not a.store and (a.plan, a.outages, a.flatten, a.week) == (b.plan, b.outages, b.flatten, b.week)
    modes = [soak.seed_mode(s) for s in range(40)]
    assert modes.count("store") == 4 and modes.count("wide") == 1 and modes.count("nets_off") == 2
    assert soak.result_record("x", 1, 3, [], {}, store_seeds=2)["store_seeds"] == 2


def test_the_index_is_half_dated_keys_like_the_live_store():
    assert len(set(PLAIN_NAMES) | set(DATED_NAMES)) == len(PLAIN_NAMES) + len(DATED_NAMES) > 100
    assert np.isclose(len(PLAIN_NAMES), len(DATED_NAMES), atol=5)
