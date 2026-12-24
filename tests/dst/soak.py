"""The timed soak of the deterministic simulation (M12 ticket 3.2, #464): fresh seeds until the time is up.

    PYTHONHASHSEED=0 PYTHONPATH=src python tests/dst/soak.py --minutes 20 [--first SEED] [--jobs 4] [--hunt 40]
        [--drills "refused start loop"]

Seeds run in `--jobs` processes from `--first` on (default: a start drawn from the clock, printed, so that every
night searches seeds nobody has run). Exit code 1 when a seed breaks an invariant; `--out` gets a Markdown report
with each failing seed, its violations, the end of its trace and the command that runs it again (the nightly job
puts it into an issue). `--json` gets the same result for machines (auto-release, audit 3 T-2): the commit, the
seeds run and failed, the drills; the release workflow reads it from the night's artifact and tags only a commit
whose soak ran at least its minimum of seeds with none failing.

Audit 3, T-7 (#862): one seed in twenty (`seed % 20 == 10`) runs on the big book of 80 names; #849: one in forty
(`seed % 40 == 30`) on the big book over the full index's store keys (invariant 16).
Audit 3, T-5 (#860): every fourth seed (`seed % 4 == 0`) runs in the liveness mode (two faults kept for the last
session, tests/dst/test_dst_liveness.py); its report and regression line say so.

Coverage (audit 2, 5.20): the report says what the night reached besides the faults: the weeks, the book stop's
modes (`band`: seeds judged by a band table, with the passes it judged and the alerts it raised), the corporate
actions the venue applied (split, spin-off, merger: also in the fault kinds as ca_split, ca_spinoff, ca_merger), and
with `--drills NAME ...` the fail-safe drills played once (tests/drills; the nightly job plays the refused-start
loop, exit code 5). A drill that fails is a failure of the soak.

`--hunt N`: afterwards, for each planted bug of scenarios.py, random seeds are run with the bug planted until one
breaks an invariant, at most N. How many seeds each took says how far the random search reaches (the hand-written
scenarios of test_dst.py find each for certain); a bug no seed found is listed, and is not a failure.
Audit 3, T-4 (#859): a seed counts as finding a plant only when it passes without the plant (its baseline, run
once) and one of its violations with the plant carries the plant's own word (`FINDINGS`), as the hand-written
teeth tests require. A seed that fails anyway proves nothing about the plant; the report says how many were skipped.
"""

from __future__ import annotations

import argparse
import json
import logging
import multiprocessing as mp
import os
import sys
import time
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

PLANT: str | None = None


def _init(plant: str | None) -> None:
    logging.disable(logging.CRITICAL)
    import net_guard

    net_guard.install()  # #1440: a seed never reaches a blocked host; an attempt fails the seed (_run)
    if plant is not None:
        import pytest
        from scenarios import FINDINGS

        FINDINGS[plant][1](pytest.MonkeyPatch())  # for the life of this worker process


LIVENESS_EVERY = 4  # audit 3, T-5 (#860): every fourth seed of the soak runs in the liveness mode
BOOK_EVERY = 20  # audit 3, T-7 (#862): and one in twenty (seed % 20 == 10) on the big book (about 15 times slower)
WIDE_EVERY = 40  # #849: and one in forty (seed % 40 == 30) on the big book over the full index (about 80 times slower)
NETS_OFF_EVERY = 20  # M38 Q1 (#1916): and one in twenty (seed % 20 == 5) on the big book as a Custom run with every
# safety net off on paper (profiles.ALL_OFF, read by the engine from the run's profile)

STORE_EVERY = 10  # audit 8, T8-1: and one in ten (seed % 10 == 7) on a real daily store that the real night job fills
# (nightstore.py), through the live loader, the daily entry checks and the corporate-action guard (about 3 times slower)


def _run(seed: int) -> tuple[int, bool, str, dict]:
    import net_guard
    from world import run_seed

    net_guard.take()
    try:
        from profiles import ALL_OFF, saved
        from world import BOOK_NAMES

        mode = seed_mode(seed)
        wide = mode == "wide"
        res = run_seed(seed, liveness=seed % LIVENESS_EVERY == 0 and not wide,
                       book=BOOK_NAMES if mode in BIG else 0, wide=wide, store=mode == "store",
                       switches=saved(ALL_OFF) if mode == "nets_off" else ())
    except Exception as e:  # the harness itself broke: that is a failure of the seed too
        import traceback

        return seed, False, f"seed {seed}: the simulation raised {type(e).__name__}: {e}\n{traceback.format_exc()}", {}
    tried = net_guard.take()
    if tried:  # #1440: the engine may take the refusal for an outage and go on; the seed fails all the same
        return seed, False, f"seed {seed}: tried to reach a blocked host (#1440):\n" + "\n".join(tried), {}
    return seed, res.ok, res.report(tail=80), res.stats


def _hunt_run(seed: int) -> tuple[int, bool, list[str]]:
    """The hunt's run of a seed (#859): its violations, so the caller can look for the plant's word."""
    import net_guard
    from world import run_seed

    net_guard.take()
    try:
        res = run_seed(seed)
    except Exception as e:
        return seed, False, [f"the simulation raised {type(e).__name__}: {e}"]
    tried = net_guard.take()
    if tried:  # T6-13 (#1688): as `_run` (#1440): an attempt to reach a blocked host fails the seed
        return seed, False, ["tried to reach a blocked host (#1440): " + "; ".join(tried)]
    return seed, res.ok, list(res.violations)


def hunt_verdict(baseline_ok: bool, ok: bool, violations: list[str], word: str) -> str:
    """#859: "found" only for a seed that passes unplanted and whose planted run breaks an invariant in the plant's
    own words; "baseline" for a seed that fails without the plant (it proves nothing); otherwise "missed"."""
    if not baseline_ok:
        return "baseline"
    if not ok and any(word in v for v in violations):
        return "found"
    return "missed"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--minutes", type=float, default=10.0)
    ap.add_argument("--first", type=int, default=None)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--hunt", type=int, default=0, metavar="N")
    ap.add_argument("--max-seeds", type=int, default=None, help="stop after this many seeds (tests)")
    ap.add_argument("--drills", nargs="*", default=[], metavar="NAME", help="fail-safe drills to play once (5.20)")
    ap.add_argument("--json", type=Path, default=None, help="the result for the release workflow (soak.json)")
    ap.add_argument("--commit", default=os.environ.get("GITHUB_SHA", ""), help="the commit (default $GITHUB_SHA)")
    a = ap.parse_args(argv)
    first = a.first if a.first is not None else 1_000_000 + int(time.time()) % 1_000_000_000
    deadline = time.monotonic() + a.minutes * 60
    print(f"soak: seeds from {first}, {a.minutes:g} minutes, {a.jobs} processes", flush=True)
    done, failed, kinds = 0, [], set()
    book_seeds = wide_seeds = store_seeds = 0  # T-2 (audit 4): counted apart in soak.json
    totals = {"kills": 0, "pauses": 0, "faults": 0, "watchdog_acts": 0, "tick_errors": 0}
    cover = Coverage()
    ctx = mp.get_context("spawn")
    with ctx.Pool(a.jobs, initializer=_init, initargs=(None,)) as pool:
        seeds = iter(range(first, first + 10_000_000))
        pending = [pool.apply_async(_run, (next(seeds),)) for _ in range(a.jobs)]
        while pending:
            r = pending.pop(0)
            seed, ok, report, stats = r.get()
            done += 1
            wide_seeds += seed_mode(seed) == "wide"
            store_seeds += seed_mode(seed) == "store"
            book_seeds += seed_mode(seed) in BIG
            kinds |= set(stats.get("fault_kinds") or ())
            cover.add(stats)
            for k in totals:
                totals[k] += int(stats.get(k) or 0)
            if not ok:
                failed.append((seed, report))
                print(report, flush=True)
            if time.monotonic() < deadline and (a.max_seeds is None or done + len(pending) < a.max_seeds):
                pending.append(pool.apply_async(_run, (next(seeds),)))
    print(f"soak: {done} seeds, {len(failed)} failed; {totals}; {len(kinds)} kinds of fault injected", flush=True)
    drilled = play_drills(a.drills)
    print(f"soak coverage: {cover.line()}", flush=True)
    lines = [f"{done} seeds from {first}: {len(failed)} failed.", "",
             f"Injected over the run: {totals}; kinds of fault: {', '.join(sorted(kinds)) or 'none'}.", "",
             "### Coverage", "", *cover.lines(), *[f"- drill {n}: {v}" for n, v in drilled.items()], ""]
    for seed, report in failed[:5]:
        lines += [f"### seed {seed}", "", "```", report, "```", ""]
    if len(failed) > 5:
        lines += [f"... and {len(failed) - 5} more: {', '.join(str(s) for s, _ in failed[5:40])}", ""]
    if a.hunt:
        from scenarios import FINDINGS

        lines += ["### Planted bugs found by random seeds", ""]
        hunted = range(first, first + a.hunt)
        with ctx.Pool(a.jobs, initializer=_init, initargs=(None,)) as pool:  # #859: the baseline, unplanted
            baseline = {seed: ok for seed, ok, _ in pool.imap(_hunt_run, hunted)}
        bad = sorted(s for s, ok in baseline.items() if not ok)
        if bad:
            lines += [f"Seeds that fail without any plant, not counted for any plant: {', '.join(map(str, bad))}", ""]
        for name in sorted(FINDINGS):
            found, n = None, 0
            word = FINDINGS[name][2]
            with ctx.Pool(a.jobs, initializer=_init, initargs=(name,)) as pool:
                for seed, ok, violations in pool.imap(_hunt_run, hunted):
                    n += 1
                    if hunt_verdict(baseline[seed], ok, violations, word) == "found":
                        found = seed
                        break
            line = f"- {name}: " + (f"seed {found}, the {n}th tried" if found else f"none of {a.hunt} seeds") \
                + (f" ({len(bad)} failing unplanted skipped)" if bad else "")
            print(line, flush=True)
            lines.append(line)
    if a.out is not None:
        a.out.write_text("\n".join(lines) + "\n")
    drills_ok = all(v.startswith("PASS") for v in drilled.values())
    if a.json is not None:
        a.json.write_text(json.dumps(result_record(a.commit, first, done, [s for s, _ in failed], drilled,
                                                   book_seeds=book_seeds, wide_seeds=wide_seeds,
                                                   store_seeds=store_seeds), indent=1) + "\n")
    return 1 if failed or not drills_ok else 0


BIG = ("book", "wide", "nets_off")  # the modes on the big book


def seed_mode(seed: int) -> str:
    """The soak's mode of a seed (`_run`): "wide" (the big book over the full index), "book" (the big book),
    "nets_off" (the big book as a Custom run with every net off on paper, M38 Q1), "store" (the live data chain on a
    store the night job fills, audit 8 T8-1) or ""."""
    if seed % WIDE_EVERY == 3 * WIDE_EVERY // 4:
        return "wide"
    if seed % NETS_OFF_EVERY == NETS_OFF_EVERY // 4:
        return "nets_off"
    if seed % STORE_EVERY == 7:
        return "store"
    return "book" if seed % BOOK_EVERY == BOOK_EVERY // 2 else ""


def result_record(commit: str, first: int, seeds: int, failed: list[int], drills: dict[str, str],
                  book_seeds: int = 0, wide_seeds: int = 0, store_seeds: int = 0) -> dict:
    """The soak's result as the release workflow reads it (soak.json in the `dst-soak` artifact): `green` only when
    seeds ran, none failed and every drill passed. The workflow checks `commit` against the run's own commit."""
    drills_ok = all(v.startswith("PASS") for v in drills.values())
    return {"format": 1, "commit": commit, "first_seed": first, "seeds": seeds, "book_seeds": book_seeds,
            "wide_seeds": wide_seeds, "store_seeds": store_seeds, "failed": len(failed),
            "failed_seeds": sorted(failed)[:200], "drills": drills, "drills_ok": drills_ok,
            "green": seeds > 0 and not failed and drills_ok}


class Coverage:
    """Audit 2, 5.20: what the seeds reached besides the faults (each seed's `Result.stats`)."""

    def __init__(self) -> None:
        self.weeks: dict[str, int] = {}
        self.modes: dict[str, int] = {}
        self.actions: dict[str, int] = {}  # corporate action -> seeds that met it
        self.band_checks = self.band_alerts = 0
        self.nights: dict[str, int] = {}  # audit 8, T8-1: the drawn nights of the store seeds
        self.kept = 0  # seeds of the liveness mode in which a kept fault hit (audit 3, T-5)

    def add(self, stats: dict) -> None:
        if not stats:
            return
        self.kept += bool(stats.get("kept"))
        for d, k in ((self.weeks, stats.get("week")), (self.modes, stats.get("book_stop"))):
            if k:
                d[k] = d.get(k, 0) + 1
        for k in stats.get("nights") or ():
            self.nights[k] = self.nights.get(k, 0) + 1
        for k in stats.get("corporate_actions") or ():
            self.actions[k] = self.actions.get(k, 0) + 1
        self.band_checks += int(stats.get("band_checks") or 0)
        self.band_alerts += int(stats.get("band_alerts") or 0)

    def lines(self) -> list[str]:
        def fmt(d: dict) -> str:
            return ", ".join(f"{k} {v}" for k, v in sorted(d.items())) or "none"

        return [f"- weeks (seeds): {fmt(self.weeks)}",
                f"- book stop mode (seeds): {fmt(self.modes)}; band checks {self.band_checks}, band alerts "
                f"{self.band_alerts}",
                f"- corporate actions (seeds that met one): {fmt({k: self.actions.get(k, 0) for k in CA})}",
                f"- nights on a real daily store: {fmt(self.nights)}",
                f"- liveness mode: {self.kept} seeds met a fault kept for the last session"]

    def line(self) -> str:
        return "; ".join(x[2:] for x in self.lines())


CA = ("split", "spin_off", "cash_merger")


def play_drills(names: list[str]) -> dict[str, str]:
    """The named fail-safe drills of tests/drills, each played once: name -> "PASS ..." or "FAIL ..."."""
    if not names:
        return {}
    import tempfile

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "drills"))
    import drills

    out = {}
    for name in names:
        with tempfile.TemporaryDirectory(prefix="kb-soak-drill-") as d:
            rec = drills.run(name, Path(d))
        n_ok = sum(c.ok for c in rec.checks)
        verdict = "PASS" if rec.ok else "FAIL"
        out[name] = f"{verdict} ({n_ok}/{len(rec.checks)} checks, {rec.seconds} s)" + (
            "" if rec.ok else ": " + "; ".join([rec.error or "", *(str(c) for c in rec.checks if not c.ok)])[:600])
        print(f"soak drill {name}: {out[name]}", flush=True)
    return out


if __name__ == "__main__":
    raise SystemExit(main())
