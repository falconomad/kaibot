"""Audit 3 T-12 (#867): `kaibot.engine.__main__.main()` itself, run for three passes of its loop.

Until now every test drove the loop's pieces (`start_or_refuse`, `before_tick`, `make_beat`, ...) or a copy of the
loop (tests/dst/world.py `one_pass`, tests/test_outage_drill.py `Sim`); `main()` was never run, so a change to the
ORDER of its start-up steps passed every test. Here the real `main()` runs on the simulation's world (tests/dst):
the live process's engine (`Engine(intraday=False)`, the book loop) behind the lease's fence, its journal and
`JournalStore`, the simulated venue and Supabase. Only what main() takes from the host is replaced: the settings
(`Settings.from_env`), `build()` (it would build Alpaca's clients; the world's engine is built as `World.boot`
builds it, without its start), the wall clock and `time.sleep` (one simulated second each, so a pass is ten), the
signal handlers (the test sends the SIGTERM after the third pass) and the engine's own fetch (off).

What main() does is recorded in order and must be, step for step:

    the settings, build()            nothing else before the engine exists
    the lease object, the gap watch's read of the last heartbeat (BEFORE this engine writes its own: engine/gap.py)
    start_or_refuse                  the lease is taken, the journal verified, the engine started
    the gap watch's after_start, the fetch, the pid file (only once the start went through: the watchdog's local
                                     check reads it as "an engine runs here")
    the replicator: made, its schema detected, started (only with the lease: rows to Supabase)
    three passes: before_tick (lease, commands), the tick, the conflicts/news reports, the heartbeat (renews the lease)
    the stop: the "stopped" heartbeat, the replicator stopped, the lease released

The done-when of #867: swapping two start-up steps in a copy of the module fails this test
(`test_a_copy_with_two_start_up_steps_swapped_fails`, which runs the same check on such a copy).
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import sys
import threading
import types
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
import pytest
from scenarios import quiet_in
from world import THANKSGIVING, World, et

from kaibot.engine import __main__ as engine_main
from kaibot.engine import live_daily as ld
from kaibot.engine.core import Engine
from kaibot.engine.journal import JournalStore, Replicator
from kaibot.engine.lease import EngineLease, machine_key
from kaibot.engine.market import LiveMarket
from kaibot.engine.official_close import DailyCloses
from kaibot.risk.profiles import load_profiles

MAIN_PY = Path(engine_main.__file__)
PASSES = 3

# main()'s steps, in the order they must happen (see the module's docstring)
START = ["settings", "build", "lease made", "gap before_start", "start_or_refuse", "gap after_start", "fetch",
         "pid file", "replicator made", "replicator detect", "replicator start"]
PASS = ["before_tick", "tick", "report_conflicts", "heartbeat"]
STOP = ["heartbeat stopped", "replicator stop", "lease release"]
EXPECTED = START + PASS * PASSES + STOP


def _engine(w: World) -> Engine:
    """The engine of `World.boot`, the live process's (book loop), without its start: main() starts it."""
    from kaibot.engine.journal import Journal

    journal = Journal(w.jpath, w.clock)
    store = JournalStore(journal, w.remote, live=True, mono=w.mono)
    market = LiveMarket(w.data, list(w.stocks), {s: "XLK" for s in w.stocks}, "SPY", w.root / "hist",
                        lambda: pd.Series(18.0, index=pd.date_range("2025-01-01", "2026-12-31")))
    eng = Engine(w.broker, market, store, load_profiles(), set(), now=w.clock,
                 daily=lambda e: ld.for_engine(e, w.load, rules=w.rules), recent_actions=w.recent_actions,
                 intraday=False, strategies={lv: [] for lv in load_profiles()}, official_closes=DailyCloses(w.data))
    eng.market.candidates_at = lambda m: pd.DataFrame()
    eng.sleep = lambda s: None
    eng.monotonic = w.mono
    return eng


def run_main(mod, tmp_path: Path, monkeypatch) -> tuple[list[str], World, Engine]:
    """`mod.main()` on the world for PASSES passes; what it did, in order."""
    monkeypatch.setenv("KAIBOT_MULTIDAY", "on")
    monkeypatch.setenv("KAIBOT_ENGINE_FETCH", "0")
    monkeypatch.setattr(sys, "argv", ["kaibot.engine"])
    w = World(quiet_in(THANKSGIVING, {THANKSGIVING.days[1]: ("B",)}, lease=True), tmp_path / "world")
    # the morning of the first session, before the open: the run's command is applied, the ticks see the session
    w.clock.set(et(THANKSGIVING.days[1], "09:00", 7))
    eng = _engine(w)
    did: list[str] = []
    passes = {"n": 0}
    handlers: dict = {}
    host = "dst"

    def note(what):
        did.append(what)

    settings = types.SimpleNamespace(data_dir=tmp_path / "data", engine_name="engine")
    settings.data_dir.mkdir()
    monkeypatch.setattr(mod, "Settings", types.SimpleNamespace(from_env=lambda: note("settings") or settings))
    monkeypatch.setattr(mod, "build", lambda s: note("build") or eng)

    def lease(store, holder, host_, journal=None, state_dir=None):
        note("lease made")
        lz = EngineLease(store, holder, host_, mono=w.mono, wall=lambda: w.clock().timestamp(), journal=journal,
                         machine=machine_key(host_, "UUID-DST"), state_dir=state_dir)  # #1175
        release = lz.release
        lz.release = lambda *a, **k: (note("lease release"), release(*a, **k))[1]
        return lz

    monkeypatch.setattr(mod, "EngineLease", lease)

    class Gaps(mod.GapWatch):
        def __init__(self, *a, **k):
            super().__init__(*a, **{**k, "now": w.clock})

        def before_start(self, remote):
            note("gap before_start")
            return super().before_start(remote)

        def after_start(self):
            note("gap after_start")
            return super().after_start()

    monkeypatch.setattr(mod, "GapWatch", Gaps)

    def wrap(name, label=None):
        f = getattr(mod, name)

        def g(*a, **k):
            out = f(*a, **k)
            note(label or name)
            return out
        monkeypatch.setattr(mod, name, g)

    wrap("start_or_refuse")
    wrap("write_pid_file", "pid file")
    wrap("before_tick")
    monkeypatch.setattr(mod, "engine_fetch", types.SimpleNamespace(for_engine=lambda e: note("fetch")))

    class Rep(Replicator):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.clock = w.mono
            note("replicator made")

        def detect(self):
            # main()'s own call, at the start (its thread asks too when it pumps, and so does the flush at the stop)
            if threading.current_thread() is threading.main_thread() and "replicator start" not in did:
                note("replicator detect")
            return super().detect()

        def start(self, every_s: float = 2.0):
            note("replicator start")
            return super().start(every_s)

        def stop(self, flush_s: float = 10.0):
            note("replicator stop")
            return super().stop(flush_s)

    monkeypatch.setattr(mod, "Replicator", Rep)

    tick = eng.tick
    in_tick = {"now": False}

    def ticked():
        note("tick")
        in_tick["now"] = True
        try:
            return tick()
        finally:
            in_tick["now"] = False

    eng.tick = ticked
    beat = eng.store.heartbeat

    def heartbeat(process, detail):
        if detail.get("state") == "stopped":
            note("heartbeat stopped")
        elif "lease" in detail and not in_tick["now"]:  # main()'s beat, not a progress beat inside a long tick
            note("heartbeat")
        return beat(process, detail)

    eng.store.heartbeat = heartbeat

    report = mod.report_conflicts

    def conflicts(e, rep):
        note("report_conflicts")
        passes["n"] += 1
        return report(e, rep)

    monkeypatch.setattr(mod, "report_conflicts", conflicts)

    def sleep(s):
        """One simulated second per call (six, so every pass is a new minute and ticks); the venue trades each
        minute's bar as the world's loop does. After the last pass: the SIGTERM launchd sends at a stop."""
        before = w.clock()
        w.clock.set(before + timedelta(seconds=6 * s))
        if w.clock().replace(second=0) != before.replace(second=0):
            w.sim.advance(w.clock().replace(second=0, microsecond=0))
        if passes["n"] >= PASSES and "term" not in passes:
            passes["term"] = True
            handlers[mod.signal.SIGTERM](mod.signal.SIGTERM, None)

    monkeypatch.setattr(mod, "time", types.SimpleNamespace(sleep=sleep, monotonic=w.mono, time=lambda: w.clock()
                                                           .timestamp()))

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            t = w.clock()
            return t.astimezone(tz) if tz is not None else t.astimezone(UTC).replace(tzinfo=None)

    monkeypatch.setattr(mod, "datetime", Clock)
    monkeypatch.setattr(mod, "signal", types.SimpleNamespace(
        SIGINT=2, SIGTERM=15, signal=lambda sig, h: handlers.__setitem__(sig, h)))
    monkeypatch.setattr(mod.socket, "gethostname", lambda: host)
    try:
        mod.main()
    finally:
        with contextlib.suppress(Exception):
            eng.journal.close()
    return did, w, eng


def test_main_runs_three_passes_in_its_order(tmp_path, monkeypatch):
    did, w, eng = run_main(engine_main, tmp_path, monkeypatch)
    assert did == EXPECTED, "\n".join(f"{i:2} {a!r:24} {b!r}" for i, (a, b) in
                                      enumerate(zip(did + [""] * 40, EXPECTED + [""] * 40, strict=False))
                                      if a or b)
    # and what those steps left: the run (the command applied by the first pass), the lease released at the clean
    # stop, the last heartbeat "stopped", the pid file, the engine's start and stop in the replica
    assert eng.run and eng.run["status"] in ("scheduled", "running"), "the first pass applied the new-run command"
    rows = w.replica.tables
    assert not [r for r in rows.get("engine_lease", []) if r.get("holder")], rows.get("engine_lease")
    hb = [r for r in rows.get("heartbeat", []) if r["process"] == "engine"]
    assert hb and hb[-1]["detail"]["state"] == "stopped"
    assert (tmp_path / "data" / engine_main_pid_file()).exists()
    kinds = [r.get("type") for r in rows.get("event", [])]
    assert "engine_start" in kinds and "engine_stop" in kinds, kinds


def engine_main_pid_file() -> str:
    from kaibot.engine.failsafe import PID_FILE

    return PID_FILE


def _statements(src: str) -> dict[str, tuple[int, int]]:
    """main()'s top-level statements: their source text -> (first line, last line), 1-based."""
    tree = ast.parse(src)
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
    lines = src.splitlines()
    return {"\n".join(lines[s.lineno - 1:s.end_lineno]).strip(): (s.lineno, s.end_lineno) for s in fn.body}


def swapped_copy(a: str, b: str, tmp_path: Path):
    """A copy of engine/__main__.py with main()'s statements starting `a` and `b` swapped, imported as a module."""
    src = MAIN_PY.read_text()
    st = _statements(src)
    (ka,) = [k for k in st if k.startswith(a)]
    (kb,) = [k for k in st if k.startswith(b)]
    (a0, a1), (b0, b1) = sorted([st[ka], st[kb]])
    lines = src.splitlines()
    ind = lines[a0 - 1][: len(lines[a0 - 1]) - len(lines[a0 - 1].lstrip())]
    first, second = lines[a0 - 1:a1], lines[b0 - 1:b1]
    assert all(x.startswith(ind) for x in first + second if x.strip())
    out = lines[:a0 - 1] + second + lines[a1:b0 - 1] + first + lines[b1:]
    path = tmp_path / "main_copy.py"
    path.write_text("\n".join(out) + "\n")
    spec = importlib.util.spec_from_file_location("kaibot_engine_main_copy", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# two swaps of start-up steps, each of which the order above forbids
SWAPS = {
    "the gap watch reads the heartbeat after the start": ("with contextlib.suppress(Exception):  # a report only",
                                                        "mode = start_or_refuse("),
    "the pid file before the lease": ("mode = start_or_refuse(", "write_pid_file("),
}


@pytest.mark.parametrize("swap", list(SWAPS))
def test_a_copy_with_two_start_up_steps_swapped_fails(swap, tmp_path, monkeypatch):
    """#867's done-when: the check above notices two start-up steps swapped (in a copy: the module is not edited)."""
    mod = swapped_copy(*SWAPS[swap], tmp_path)
    try:
        did, _, _ = run_main(mod, tmp_path, monkeypatch)
    except (SystemExit, Exception):  # a copy that no longer starts at all: noticed too
        return
    assert did != EXPECTED, f"{swap}: the copy ran main() in the same order"


def test_the_copy_without_a_swap_passes(tmp_path, monkeypatch):
    """The copy mechanism itself changes nothing: a statement swapped with itself runs main() in the order."""
    src = MAIN_PY.read_text()
    path = tmp_path / "main_copy.py"
    path.write_text(src)
    spec = importlib.util.spec_from_file_location("kaibot_engine_main_copy0", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    did, _, _ = run_main(mod, tmp_path, monkeypatch)
    assert did == EXPECTED

