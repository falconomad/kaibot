"""Audit 3, T-8 (M25 11.7, #864): the crash sweep over a matrix of scenarios (crash_matrix.py), a double kill on the
order path, and a floor of crash points per engine module.

Budget (KAIBOT_CRASH_MATRIX): unset (the ordinary `ci` run) every sixteenth order-path point of each case; `order` (the
`dst` workflow's `seeds` job, every pull request) every order-path point; `all` (the nightly `crash-matrix` job)
every point of every case.
"""

from __future__ import annotations

import os
from collections import Counter

import pytest
from crash_matrix import CASES, DOUBLE, FLOOR, by_module, points, run

from kaibot.engine.orders import OrderManager

MODE = os.environ.get("KAIBOT_CRASH_MATRIX", "")
PHASES = ("before", "after")
SLICES = 4


@pytest.fixture(scope="module", autouse=True)
def _watchdog_intraday_on():
    """#1713 (audit 6, E36-7 #1544): with the intraday path off (config/profiles.yaml, the live default) the watchdog
    sells no shares the book does not show. The `two_sleeves` case is about booking such a sale to both sleeves
    (#855) and the kills around it, so the matrix runs the watchdog with the intraday path on (the only case with a
    watchdog). The live default is tested by `test_two_sleeves_with_the_intraday_path_off_sells_nothing` below."""
    from kaibot.engine.watchdog import Watchdog

    real = Watchdog.__init__

    def init(self, *a, **k):
        k.setdefault("intraday", True)
        real(self, *a, **k)

    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(Watchdog, "__init__", init)
        yield


@pytest.fixture(scope="module")
def baselines(_watchdog_intraday_on):
    return {name: run(case) for name, case in CASES.items()}


def _selected(o) -> list[int]:
    if MODE == "all":
        return points(o, order_path=False)
    pts = points(o, order_path=True)
    return pts if MODE == "order" else pts[::16]


def _sleeve_pairs(o) -> list[int]:
    """The crash points between two fill entries the order manager writes for one fail-safe sale's two sleeves."""
    return [k for k in range(1, len(o.effects)) if o.effects[k - 1][0] == "journal.fill"
            and o.effects[k][0] == "journal.fill" and o.modules[k - 1] == "orders"]


def test_each_case_runs_clean_and_reaches_what_it_is_for(baselines):
    for name, o in baselines.items():
        assert o.violations == [] and o.fired == [], (name, o.violations)
    mods = {name: by_module(o) for name, o in baselines.items()}
    assert mods["flatten"]["flatten"] >= 1 and baselines["flatten"].end == {}
    assert _sleeve_pairs(baselines["two_sleeves"]), "the watchdog's sale is booked to both sleeves"
    assert mods["lease"]["lease"] >= 1
    assert any(w == "journal.split" for w, _ in baselines["split"].effects)
    assert not _sleeve_pairs(baselines["base"])  # the old single scenario never books a fail-safe sale


def test_no_engine_module_of_the_floor_is_without_crash_points(baselines):
    total = Counter()
    for o in baselines.values():
        total.update(by_module(o))
    missing = [m for m in FLOOR if not total.get(m)]
    assert not missing, (missing, dict(total))
    print("crash points by module (#864):", dict(sorted(total.items())))


@pytest.mark.parametrize("part", range(SLICES))
@pytest.mark.parametrize("phase", PHASES)
@pytest.mark.parametrize("name", sorted(CASES))
def test_a_kill_at_the_crash_points_of_each_case_recovers(baselines, name, phase, part):
    base = baselines[name]
    pts = [k for i, k in enumerate(_selected(base)) if i % SLICES == part]
    broken = {}
    for k in pts:
        o = run(CASES[name], k, phase)
        found = list(o.violations)
        if len(o.fired) != 1:
            found.append(f"killed at {o.fired}, expected once")
        if sorted(o.end) != sorted(base.end):
            found.append(f"ended holding {o.end}, the uninterrupted run {base.end}")
        if found:
            broken[f"{name} {k} {phase} {base.effects[k - 1][0]} [{base.modules[k - 1]}]"] = found[:3]
    assert not broken, broken


def test_a_second_kill_at_the_resend_still_recovers(baselines):
    """The double kill: before each venue submit of D2's window, and again before the restarted process's first
    venue submit (the resend of the dead process's intent, #775)."""
    base = baselines["base"]
    pts = [k for k, (w, _) in enumerate(base.effects, start=1) if w.startswith("venue.submit ") and "-20260804-" in w]
    assert pts
    for k in pts:
        o = run(DOUBLE, k, "before")
        assert len(o.fired) == 2 and "second kill" in o.fired[1], o.fired
        assert o.violations == [] and sorted(o.end) == sorted(base.end), (k, o.violations[:3], o.end)


def test_a_two_sleeve_booking_without_its_shared_record_is_found(baselines, monkeypatch):
    """The ticket's planted bug: #855's shared record taken away (each sleeve's fill entry no longer names all the
    sale's sleeves, so a booking a kill cuts short cannot be completed). The old sweep's single scenario never books
    a fail-safe sale (see above); the matrix's kill between the two sleeves' entries finds it."""
    real = OrderManager._append

    def planted(self, kind, body):
        if kind == "fill" and body.get("sleeves"):
            body = {k: v for k, v in body.items() if k != "sleeves"}
        return real(self, kind, body)

    monkeypatch.setattr(OrderManager, "_append", planted)
    k = _sleeve_pairs(baselines["two_sleeves"])[0]
    o = run(CASES["two_sleeves"], k, "after")
    assert any("are not the venue's" in v for v in o.violations), o.violations


def test_two_sleeves_with_the_intraday_path_off_sells_nothing(monkeypatch):
    """#1713 (audit 6, E36-7 #1544): the live default. B's fills are hidden from the book, so at D2's close the
    watchdog sees 46 shares no sleeve explains: they are multi-day shares, so it lists them and sells none (the old
    run sold them and booked the sale to both sleeves). The run stays clean and B leaves by the rules' own sales,
    one per sleeve, once its fills are booked."""
    from kaibot.engine.watchdog import Watchdog

    real = Watchdog.__init__

    def init(self, *a, **k):
        k["intraday"] = False
        real(self, *a, **k)

    monkeypatch.setattr(Watchdog, "__init__", init)
    o = run(CASES["two_sleeves"])
    assert o.violations == [] and o.fired == [], o.violations
    assert not _sleeve_pairs(o)
    b_sells = [w for w, _ in o.effects if w.startswith("venue.submit B sell")]
    assert len(b_sells) == 2 and all("-B-20260805-sell-" in w for w in b_sells), b_sells
    assert sorted(o.end) == ["C"]  # as the run with the watchdog sale ends
