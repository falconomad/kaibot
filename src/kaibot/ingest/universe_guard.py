"""The universe guard (audit 3, #843, findings T-1 and D-4): how many current S&P 500 members the daily store holds a
key of, said in numbers at every evening and refused, buys only, when too many are missing.

Why: the live view (`engine/daily_report.load_store`, mode "pit") matches the store's keys to the membership with a
non-strict key map. A current member without a key is simply not a column: #812 dropped 225 of 500 that way and
every test stayed green, and today a store missing every eighth member's key still loads 651 of 714 companies
without a word. One missing member must not stop an evening (a rename the store has not caught up with, an index
addition before its first fetch: it is held back and named). Dozens missing is a broken store.

    cov = coverage(store_keys, membership, universe_file)   # pure: the counts and the names
    why = refusal(cov)                                      # None, or the reason, naming the members

The guard runs as the daily-data check `universe_incomplete` (ingest/entry_checks, on by default): it blocks every
BUY of the multi-day path while it refuses and never a sale, exit, stop or flatten; the decision itself is taken as
usual. Its counts are in the heartbeat's `multi_day.data_checks.universe` at every check.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

# refuse when more than this share of current members has no key (T-1: "below 99% of current members"); with 500
# members: up to 5 are held back and named, the 6th missing refuses
MAX_MISSING_SHARE = 0.01
MIN_MISSING_ALLOWED = 1  # a small index still lets one member wait for its first fetch
SHOWN = 20  # names in one refusal (the count is always whole)


def candidates(store_keys: Iterable[str], cfg: Mapping) -> list[str]:
    """The columns `daily_report.load_store` offers the key map in mode "pit": the universe file's stocks, then
    every other key of the store except the sector ETFs and the market (the same list, in the same order)."""
    stocks = [str(s) for syms in cfg["sectors"].values() for s in syms]
    have = set(store_keys)
    return [*stocks, *sorted(have - set(stocks) - set(cfg["sectors"]) - {cfg["market"]})]


def coverage(store_keys: Iterable[str], membership, cfg: Mapping) -> dict:
    """The universe of the live view in numbers, from the store's keys alone (no bar is read):
    {"companies": companies of the membership, "current": current members, "with_key": current members the view has
     a column for, "keys": companies matched, "missing": [current members without a key, sorted],
     "mismatch": the key map's KeyMismatchError text, or None}.
    A current member counts as having a key when the key map matches one of the store's keys to it (`key_map` as
    the live load calls it: a stock of the universe file needs its file in the store too)."""
    from kaibot.ingest.sp500_pit import KeyMismatchError

    have = set(store_keys)
    cand = [k for k in candidates(have, cfg) if k in have]
    current = membership.current()
    try:
        km = membership.key_map(cand)
        mismatch = None
    except KeyMismatchError as e:
        km, mismatch = {}, str(e)
    missing = sorted(c for c in current if c not in km)
    return {"companies": len(membership.spells), "current": len(current), "with_key": len(current) - len(missing),
            "keys": len(km), "missing": missing, "mismatch": mismatch}


def allowed_missing(current: int) -> int:
    return max(MIN_MISSING_ALLOWED, int(current * MAX_MISSING_SHARE))


def refusal(cov: Mapping) -> str | None:
    """None while the store holds a key of all but a few current members; else why the guard refuses, with names."""
    if cov.get("mismatch"):
        return f"the daily store's keys do not match the S&P 500 membership: {cov['mismatch'][:300]}"
    missing = list(cov["missing"])
    if len(missing) <= allowed_missing(cov["current"]):
        return None
    shown = ", ".join(missing[:SHOWN]) + (f" and {len(missing) - SHOWN} more" if len(missing) > SHOWN else "")
    return (f"{len(missing)} of {cov['current']} current S&P 500 members have no key in the daily store (at most "
            f"{allowed_missing(cov['current'])} may wait for their first fetch): {shown}. Run ./scripts/fetch_daily.sh "
            "and ./scripts/check_pit_store.sh (docs/ops/pit_universe.md)")


def store_coverage(root: Path, universe_file: Path, changes: Path | None = None, today=None) -> dict:
    """`coverage` of the daily store `root` (<data>/daily) with the committed membership on `today`."""
    import yaml

    from kaibot.ingest.daily_store import DailyStore
    from kaibot.ingest.sp500_pit import CHANGES, Membership

    cfg = yaml.safe_load(Path(universe_file).read_text())
    m = Membership.load(changes=Path(changes or CHANGES), universe=Path(universe_file), today=today)
    try:
        keys = DailyStore(Path(root)).keys()
    except (FileNotFoundError, OSError):
        keys = []
    return coverage(keys, m, cfg)
