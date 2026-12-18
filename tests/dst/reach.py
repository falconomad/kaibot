"""Audit 3, T-9 (#865): what the per-PR seeds reach, checked on every change.

The `dst` workflow's seeds (200, 100 of them again in the liveness mode, 8 on the big book) each write what they
reached (`reached(result)`) to `KAIBOT_DST_REACH`, one file per seed; `python tests/dst/reach.py check DIR` then folds
them into the reach table and fails when a path of REQUIRED has no seed. A change that makes the generator, the world
or the engine stop reaching a path (a fault never drawn, a branch never taken) fails the pull request, as a broken
invariant does, instead of passing quietly with nothing to check.

The rows are read from a run's stats and trace only (no engine internals). `watchdog_close_unbooked` is #807's path:
the watchdog closes, at a close with the engine down, a position whose buy the engine has not booked yet (its
activity hidden for DROP_MINUTES' 1500 minutes: no shorter delay outlasts the next close), and the engine books both
later. Seeds 1-600 had none; `world.WATCHDOG_CLOSE_SHARE` draws the path's ingredients on a tenth of the seeds (its
own stream). Without the 1500-minute delay no seed reaches it, and the check fails (tests/dst/test_dst_reach.py).

    KAIBOT_DST_REACH=reach pytest tests/dst ...     every seed's row file under reach/
    python tests/dst/reach.py check reach [--summary FILE]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

_WATCHDOG = re.compile(r"^(\S+ \S+) watchdog: (\{.*)$")
_BUY_FILL = re.compile(r"^(\S+ \S+) journal \d+ fill coid=\S+-(\w+)-\d{8}-buy-")


def _ts(line: str) -> str:
    return line[:14]  # "MM-DD HH:MM:SS" (New York): sortable within a run's year


def watchdog_close_unbooked(stats: dict, trace: list[str]) -> bool:
    """A watchdog close of a name whose buy fill the engine booked only afterwards."""
    closes: list[tuple[str, str]] = []
    for line in trace:
        m = _WATCHDOG.match(line)
        if m and '"closed": [' in line:
            names = re.findall(r'"closed": \[([^\]]*)\]', line)
            for n in re.findall(r'"([^"]+)"', names[0] if names else ""):
                closes.append((_ts(line), n))
    if not closes:
        return False
    for line in trace:
        m = _BUY_FILL.match(line)
        if m and any(_ts(line) > t and m.group(2) == n for t, n in closes):
            return True
    return False


ROWS: dict[str, tuple[str, Callable[[dict, list[str]], bool]]] = {
    "watchdog_close_unbooked": ("#807: the watchdog closes a position whose buy is not booked yet; booked later",
                                watchdog_close_unbooked),
    "watchdog_acts": ("the watchdog acts on a stale heartbeat", lambda s, t: s.get("watchdog_acts", 0) > 0),
    "kill": ("the engine is killed at a journal step or a venue call", lambda s, t: s.get("kills", 0) > 0),
    "pause": ("the engine pauses and wakes", lambda s, t: s.get("pauses", 0) > 0),
    "mac_sleep": ("the whole Mac sleeps", lambda s, t: s.get("mac_sleeps", 0) > 0),
    "tick_error": ("a pass ends in an error the loop survives", lambda s, t: s.get("tick_errors", 0) > 0),
    "lease_lost": ("the lease is lost and the engine stops", lambda s, t: s.get("lease_lost", 0) > 0),
    "band_mode": ("the book's stop in band mode", lambda s, t: s.get("book_stop") == "band"),
    "official_close_7b": ("a session's books judged at its close plus 30 minutes (7b)",
                          lambda s, t: "7b" in s.get("close_checks", [])),
    "liveness_kept": ("a liveness seed's kept fault hits", lambda s, t: bool(s.get("kept"))),
    # audit 6, T-3 (#1684): the kinds the seeds draw since then (world.SEED_EVENTS)
    "halt_with_feed": ("a stock halted while the engine reads the halt feed",
                       lambda s, t: {"halt", "halt_feed"} <= set(s.get("host", []))),
    "journal_fail": ("the journal's disk fails and the engine lives through it",
                     lambda s, t: s.get("journal_write_fails", 0) > 0),
    "clock_back": ("the Mac's clock runs fast and steps back", lambda s, t: "clock_back" in s.get("host", [])),
    "ca_rename": ("a held stock changes its ticker", lambda s, t: "symbol_change" in s.get("corporate_actions", [])),
    "ca_stock_merger": ("a held stock is bought for the acquirer's shares",
                        lambda s, t: "stock_merger" in s.get("corporate_actions", [])),
    "dividend": ("the venue pays a dividend", lambda s, t: s.get("dividends", 0) > 0),
}
# every drawn fault kind of DEFAULT_FAULTS is a row too ("fault <kind>")
FAULT_KINDS = ("submit_timeout_accepted", "submit_timeout_lost", "lookup_lag", "listing_lag", "cancel_lost",
               "cancel_late", "fill_duplicate", "fill_dropped", "partial_fill", "hold", "rate_limit", "clock_skew",
               "mark_bad", "quote_stale", "quote_missing", "quote_zero", "quote_crossed", "write_fail",
               "write_timeout", "write_twice", "read_fail", "sale_refused", "endpoint_down", "lease_renew_fail",
               "ca_split", "ca_spinoff", "ca_merger", "network_down",
               "submit_refused", "auth_burst", "duplicate_answer")  # audit 6, T-3 (#1684)
# the rows the per-PR budget must reach (all of them but those a run of the budget meets too rarely to require;
# they are still counted in the table)
REQUIRED = (*ROWS, *(f"fault {k}" for k in FAULT_KINDS))
# lease_lost: no per-PR seed loses its lease (the first CI run of the check, #991: 0 of 308); counted, not required
NOT_REQUIRED: tuple[str, ...] = ("lease_lost",
                                  "dividend")  # audit 6 T-3: no seed draws dividends until #1779 is fixed


def reached(stats: dict, trace: list[str]) -> list[str]:
    out = [name for name, (_, f) in ROWS.items() if f(stats, trace)]
    kinds = set(stats.get("fault_kinds", []))
    out += [f"fault {k}" for k in FAULT_KINDS if k in kinds]
    return out


def write(dirname: str, key: str, stats: dict, trace: list[str]) -> None:
    d = Path(dirname)
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{key}.json").write_text(json.dumps({"seed": key, "reached": reached(stats, trace),
                                               "week": stats.get("week")}))


def note(key: str, res) -> None:
    """A seed test's run: its reach row file, when KAIBOT_DST_REACH names the directory (the `dst` workflow)."""
    d = os.environ.get("KAIBOT_DST_REACH")
    if d:
        write(d, key, res.stats, res.trace)


def table(rows: list[dict]) -> tuple[dict[str, int], list[str]]:
    counts = {name: 0 for name in REQUIRED}
    for r in rows:
        for name in r["reached"]:
            counts[name] = counts.get(name, 0) + 1
    missing = [n for n in REQUIRED if n not in NOT_REQUIRED and counts.get(n, 0) == 0]
    return counts, missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("dir")
    c.add_argument("--summary")
    a = ap.parse_args(argv)
    rows = [json.loads(p.read_text()) for p in sorted(Path(a.dir).glob("*.json"))]
    if not rows:
        print(f"no seed wrote its reach to {a.dir}", file=sys.stderr)
        return 1
    counts, missing = table(rows)
    lines = [f"Reach of the {len(rows)} seed runs (audit 3 T-9, #865)", "", "| path | seeds |", "|---|---|"]
    lines += [f"| {n}{'' if n not in NOT_REQUIRED else ' (not required)'} | {k} |" for n, k in counts.items()]
    if missing:
        lines += ["", "**Not reached:** " + ", ".join(missing)]
    text = "\n".join(lines) + "\n"
    print(text)
    if a.summary:
        with open(a.summary, "a") as f:
            f.write(text)
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
