"""Run one seed of the deterministic simulation again and print what happened (M12 ticket 3.2, #464).

    PYTHONHASHSEED=0 PYTHONPATH=src python tests/dst/run_seed.py 1234 [--trace] [--no-faults] [--only FAULT ...]
        [--week summer|thanksgiving|thanksgiving_no_calendar|march_gap|october_gap] [--book-loop | --intraday]
        [--liveness] [--book 80] [--wide] [--scripted] [--dividends] [--two-hosts]

Without --week the seed runs in the week it draws (world.week_of), on the engine that week uses.

Exit code 1 when an invariant is broken.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import replace
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]

import net_guard  # noqa: E402
import profiles  # noqa: E402
from world import WEEKS, Scenario, run_scenario  # noqa: E402

from kaibot.broker.faulty import DEFAULT_FAULTS, NO_FAULTS  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("seeds", type=int, nargs="+")
    ap.add_argument("--trace", action="store_true", help="print the whole trace, not only its end")
    ap.add_argument("--no-faults", action="store_true", help="the scenario of the seed without any fault")
    ap.add_argument("--only", nargs="*", help="only these faults of the profile")
    ap.add_argument("--log", action="store_true", help="show the engine's own log lines")
    ap.add_argument("--week", choices=[w.name for w in WEEKS], help="the week (default: the seed's own draw)")
    eng = ap.add_mutually_exclusive_group()
    eng.add_argument("--book-loop", dest="book_loop", action="store_const", const=True, default=None,
                     help="the live process's engine, Engine(intraday=False)")
    eng.add_argument("--intraday", dest="book_loop", action="store_const", const=False, help="the intraday engine")
    ap.add_argument("--liveness", action="store_true",
                    help="the liveness mode: two faults kept for the last session (audit 3, T-5)")
    ap.add_argument("--book", type=int, default=0, help="the big book of this many names (audit 3, T-7)")
    ap.add_argument("--wide", action="store_true", help="the big book on the full index's store keys (#849)")
    ap.add_argument("--scripted", action="store_true",
                    help="the big book on the scripted plan (big_plan), not the real rule (#862)")
    ap.add_argument("--dividends", action="store_true",
                    help="the seed's dividend draw at the venue, all of it (#1215; world.DIVIDEND_*_IN_SEEDS)")
    ap.add_argument("--two-hosts", dest="two_hosts", action="store_true",
                    help="the seeded two-host mode (#1215, tests/dst/hosts.py: the Mac and the VM on one lease)")
    ap.add_argument("--switches-off", default="", metavar="NAME",
                    help="a Custom profile's run with this safety switch off, or `all` (M38 Q1 #1916)")
    ap.add_argument("--store", action="store_true",
                    help="on a real daily store filled by the night job (audit 8, T8-1; tests/dst/nightstore.py)")
    a = ap.parse_args(argv)
    week = next((w for w in WEEKS if w.name == a.week), None)
    logging.basicConfig(level=logging.INFO if a.log else logging.CRITICAL)
    profile = NO_FAULTS if a.no_faults else DEFAULT_FAULTS.only(*a.only) if a.only else DEFAULT_FAULTS
    net_guard.install()  # #1440: a seed never reaches a blocked host
    bad = 0
    for seed in a.seeds:
        t0 = time.time()
        net_guard.take()
        if a.two_hosts:
            from hosts import run_two_host_seed

            w, res = run_two_host_seed(seed)
            print(res.report(tail=10_000 if a.trace else 60) if not res.ok or a.trace else f"seed {seed}: ok")
            print(f"  {time.time() - t0:.1f} s  {w.plan}")
            bad += _tried(seed) | (not res.ok)
            continue
        sc = Scenario.from_seed(seed, profile, week=week, book_loop=a.book_loop, liveness=a.liveness, book=a.book,
                                wide=a.wide, rule="scripted" if a.scripted else None,
                                dividends=True if a.dividends else None, store=a.store)
        if a.switches_off:
            sc = profiles.bad_week(seed, replace(sc, switches=profiles.saved(profiles.by_name(a.switches_off))))
        res = run_scenario(sc)
        print(res.report(tail=10_000 if a.trace else 60) if not res.ok or a.trace else f"seed {seed}: ok")
        print(f"  {time.time() - t0:.1f} s  {res.stats}")
        bad += _tried(seed) | (not res.ok)
    return 1 if bad else 0


def _tried(seed: int) -> bool:
    """#1440: the seed tried to reach a blocked host (the engine may have taken the refusal for an outage)."""
    tried = net_guard.take()
    if tried:
        print(f"seed {seed}: tried to reach a blocked host (#1440):\n" + "\n".join(tried))
    return bool(tried)


if __name__ == "__main__":
    raise SystemExit(main())
