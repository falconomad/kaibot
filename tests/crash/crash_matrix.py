"""Audit 3, T-8 (M25 11.7, #864): the crash sweep over a matrix of scenarios, not one fault-free one.

engine_crash.py (audit 2 5.19) kills the real engine at every effect of ONE scenario: two quiet sessions, a planned
restart. Its 424 crash points never reach a flatten, the booking of a fail-safe sale, the lease, a split morning or
an early close, and a module that makes no effect there (`flatten.py`, ...) has no crash point at all. This harness
runs the same kill (engine_crash.Points: before or after one numbered effect, once) in each case of `CASES`:

    base          engine_crash's scenario (two sessions, a planned restart after the window's first fills)
    flatten       B and C bought on D1, "Flatten and stop" at 11:00 on D2: the flatten's cancels, sales and end
    two_sleeves   B held by two rules (two sleeves) and bought at D1's close, its fills hidden 1500 minutes; the
                  watchdog closes the venue's B over D2's close; D3 books the sale to both sleeves (#855: one
                  shared record, a booking cut short between the two is completed)
    lease         the live process's loop with the cross-machine lease, its renewals failing now and then
    split         B held, a 2-for-1 split before D2's open (the announced ratio, #911)
    early_close   Thanksgiving week: the send in the 12:50-12:57 window of 27 Nov's 13:00 close

and `double_kill`: the base case killed before a venue submit of D2's window and killed again at the first venue
submit after the restart (the resend of #775 itself).

After each kill the Checker's invariants hold after every pass and at quiescence, and the venue ends holding the
names the case's uninterrupted run holds. Each effect is attributed to the innermost engine module on the stack
(`module_of`); `FLOOR` lists the modules each of which must have crash points somewhere in the matrix.

Budget: the `dst` workflow's `seeds` job sweeps every case's order-path points (journal order entries and venue
writes, `ORDER_PATH`); its nightly soak sweeps every point of every case (KAIBOT_CRASH_MATRIX=all).
"""

from __future__ import annotations

import os
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
for p in (HERE.parent / "dst", HERE.parent, HERE):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from engine_crash import PLAN, READY, RESTART, SEED, SKIPPED, Points, region  # noqa: E402
from scenarios import quiet, quiet_in  # noqa: E402
from world import D1, D2, THANKSGIVING, Outage, Result, Scenario, World, et  # noqa: E402

from kaibot.broker.faulty import NO_FAULTS, Forced  # noqa: E402

ORDER_PATH = ("journal.om_", "journal.fill", "journal.md_send", "journal.md_sent", "journal.md_cancel",
              "journal.split", "journal.md_decision", "venue.")
# the modules that must make crash points somewhere in the matrix (engine/<name>.py). Not here: the modules the
# simulated process never runs (the engine's own fetch, __main__'s loop, dividends: no dividend is ever drawn) and
# the read-only ones (gap watch, fence: they journal nothing and write nothing to the venue)
FLOOR = ("core", "live_daily", "orders", "bookkeeping", "flatten", "commands", "corporate", "reconcile",
         "book_risk", "lease")


@dataclass(frozen=True)
class Case:
    name: str
    scenario: Scenario
    restart: datetime | None = None  # a planned stop and start of the process between two passes
    double: bool = False  # a second kill at the first venue submit after the restart


def _two_sleeves() -> Scenario:
    return quiet({D1: ("B",), D2: ("C",)}, watchdog=True, book_loop=True, rules=2,
                 outages=(Outage(et(D2, "15:58"), 2, kill=False),), forced=(Forced("fill_dropped", "|B|buy", 1500),))


CASES: dict[str, Case] = {c.name: c for c in (
    Case("base", Scenario(SEED, {**PLAN}, READY, profile=NO_FAULTS, book_loop=True, sparse=True), RESTART),
    Case("flatten", quiet({D1: ("B", "C")}, flatten=et(D2, "11:00"), book_loop=True)),
    Case("two_sleeves", _two_sleeves()),
    Case("lease", quiet({D1: ("B",), D2: ("C",)}, book_loop=True, lease=True,
                        profile=replace(NO_FAULTS, lease_renew_fail=0.03))),
    Case("split", quiet({D1: ("B",)}, book_loop=True, forced=(Forced("ca_split", f"B|{D2}", 2),))),
    Case("early_close", quiet_in(THANKSGIVING, {"2026-11-25": ("B",), "2026-11-27": ("C",)})),
)}
DOUBLE = Case("double_kill", CASES["base"].scenario, RESTART, double=True)  # swept at D2's venue submits only


PLUMBING = ("journal", "store")  # the journal's and the store's own code: every effect passes through them


def module_of() -> str:
    """The innermost module of the engine (src/kaibot/engine/<name>.py) on the stack of the effect being made, but
    the journal's and store's plumbing (`PLUMBING`), or "outside" (the world's main loop: the replicator, the
    heartbeat)."""
    f = sys._getframe(2)
    while f is not None:
        path = f.f_code.co_filename.replace("\\", "/")
        if "/kaibot/engine/" in path and Path(path).stem not in PLUMBING:
            return Path(path).stem
        f = f.f_back
    return "outside"


class MatrixPoints(Points):
    """engine_crash.Points with each effect's module, and the double kill: after the first kill, kill again before
    the first venue submit of the restarted process."""

    def __init__(self, at: int | None = None, phase: str = "before", double: bool = False) -> None:
        super().__init__(at, phase)
        self.modules: list[str] = []
        self.double, self.second = double, False

    def __call__(self, phase: str, what: str) -> None:
        if phase == "before" and not what.startswith(SKIPPED):
            self.modules.append(module_of())
            if self.second and what.startswith("venue.submit "):
                self.second = False
                self.n += 1
                self.log.append((what, region()))
                self._fire(f"before {what} (the second kill)")
        super().__call__(phase, what)

    def _fire(self, what: str) -> None:
        if self.double and len(self.fired) == 0:
            self.second = True
        super()._fire(what)


class MatrixWorld(World):
    def __init__(self, case: Case, at: int | None = None, phase: str = "before", root: Path | None = None) -> None:
        super().__init__(case.scenario, root)
        self.case = case
        self.fuse = MatrixPoints(at, phase, case.double)
        self.remote.on_write = self.fuse
        self.restarted = case.restart is None

    def at(self, t, run: bool = True) -> None:
        if not self.restarted and t >= self.case.restart and self.eng is not None:
            self.restarted = True
            self.die("planned restart (the process is stopped between two passes)")
            self.down_until = None
        super().at(t, run)

    def run(self) -> Result:
        res = super().run()
        self.stats["kills_fired"] = list(self.fuse.fired)
        return res


@dataclass
class Outcome:
    violations: list[str]
    fired: list[str]
    effects: list[tuple[str, str]]
    modules: list[str]
    end: dict
    trace: list[str] = field(default_factory=list)


def run(case: Case, at: int | None = None, phase: str = "before") -> Outcome:
    was = os.environ.get("KAIBOT_MULTIDAY")
    try:
        w = MatrixWorld(case, at, phase)
        res = w.run()
    finally:
        if was is None:
            os.environ.pop("KAIBOT_MULTIDAY", None)
        else:
            os.environ["KAIBOT_MULTIDAY"] = was
    end = {s: float(p["qty"]) for s, p in sorted(w.sim.pos.items()) if abs(float(p["qty"])) > 1e-9}
    return Outcome(list(res.violations), list(w.fuse.fired), list(w.fuse.log), list(w.fuse.modules), end, res.trace)


def points(o: Outcome, order_path: bool) -> list[int]:
    """The crash points of a case's uninterrupted run inside the engine (effect numbers, 1-based); with
    `order_path`, only those of the order path."""
    return [k for k, ((what, _), mod) in enumerate(zip(o.effects, o.modules, strict=True), start=1)
            if mod != "outside" and (not order_path or what.startswith(ORDER_PATH))]


def by_module(o: Outcome) -> Counter:
    return Counter(m for m in o.modules if m != "outside")


def main(argv: list[str] | None = None) -> int:
    """Run one crash point of one case again: `PYTHONHASHSEED=0 PYTHONPATH=src python tests/crash/crash_matrix.py
    <case> <effect number> before|after`."""
    import logging

    a = sys.argv[1:] if argv is None else argv
    logging.disable(logging.CRITICAL)
    case = CASES[a[0]]
    base = run(case)
    k, phase = int(a[1]), a[2]
    o = run(case, k, phase)
    print(f"{case.name}: crash point {k} {phase} {base.effects[k - 1]} [{base.modules[k - 1]}]: killed at {o.fired}")
    print("violations:", *(o.violations or ["none"]), sep="\n  ")
    print(f"end {o.end}; the uninterrupted run ends with {base.end}")
    print("trace:", *o.trace[-80:], sep="\n  ")
    return 1 if o.violations or sorted(o.end) != sorted(base.end) else 0


if __name__ == "__main__":
    raise SystemExit(main())
