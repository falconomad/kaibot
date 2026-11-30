"""Does the Mac's daily store hold the point-in-time keys the live daily path reads (#812)? Read-only.

`./scripts/check_pit_store.sh` (scripts/check_pit_store.py) runs `check()` and prints `render()`. It loads the view
the way the live daily path does (`engine/live_daily.StoreLoader`, mode "pit": `daily_report.load_store` with the
live integrity gate), for the last session the store holds, and compares the store's keys with the keys
`sp500_pit.Membership.keys()` names (as-of dates pinned to `sp500_pit.STORE_DAY`).

No network, no writes, no broker: the store's parquet files and the committed membership data are only read.

The last line is one of
  OK: live path would trade N stocks
  OK: live path would trade N stocks; M members not tradable yet: store key not mapped
  FAIL: live path would stop (no orders) — missing keys          (a key mismatch: KeyMismatchError)
  FAIL: live path would stop (no orders) — <the loader's reason>  (any other reason the loader refuses the view)
  FAIL: live path would trade only N stocks — K current members have no key in the store
  FAIL: live path would trade only N stocks — K current members have no bar of <session> under the key the view reads

Audit 3, E-1: N counts only stocks the live path can name at the broker. A current index member the store holds
under a SYMBOL@ASOF key is not tradable until that key is mapped to its ticker (the live loader holds it back,
`engine/live_daily.tickers_only`): it is counted apart ("M members not tradable yet: store key not mapped"), never in
N. The report also lists the members that have no bar of the last session (a series that stopped): not in N either.

The last FAIL line is #845 (audit 3, D-3): a current member whose chosen key (`Membership.choose_key`, by the
stored bars) lacks the store's last session is not tradable that evening and is named with its key and last bar: a
ticker the vendor retired (BK for BNY), a refresh that did not reach the key, or a stock without a trade that day.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from pathlib import Path

from kaibot.ingest.sp500_pit import STORE_DAY, UNIVERSE, KeyMismatchError, Membership, store_last_bar

MAX_LISTED = 20
MISSING_KEYS = "missing keys"


def key_report(m: Membership, store_keys: Iterable[str], cfg: Mapping, last_bar=None) -> dict:
    """Expected, matched and missing keys of the pit view against the store's keys (pure, no I/O of its own).

    `last_bar` (key -> the date of its last stored bar, `sp500_pit.store_last_bar`; #845): with it the report also
    names the store's last session (the market key's last bar) and `stale_current`, the current members whose chosen
    key has no bar of that session, each with the key and its last bar."""
    have = set(store_keys)
    plain = [*cfg["sectors"], cfg["market"]]
    current = m.current()
    missing_current: list[dict] = []
    missing_former: list[dict] = []
    matched = 0
    for c in m.spells:
        keys = m.keys(c)
        if any(k in have for k in keys):
            matched += 1
            continue
        sym = m.request(c)[0]
        row = {"company": c, "expects": keys, "store_has": sorted(k for k in have if k.startswith(f"{sym}@"))}
        (missing_current if c in current else missing_former).append(row)
    try:
        m.key_map(sorted(have))
        mismatch = None
    except KeyMismatchError as e:
        mismatch = str(e)
    plain_missing = [k for k in plain if k not in have]
    session = last_bar(cfg["market"]) if last_bar is not None and cfg["market"] in have else None
    stale: list[dict] = []
    if session is not None:
        for c in sorted(current):
            k = m.choose_key(c, have, last_bar, session)
            got = last_bar(k) if k is not None else session  # no key at all: already in missing_current
            if got is None or got < session:
                stale.append({"company": c, "key": k, "last_bar": got.isoformat() if got else None})
    return {"store_day": STORE_DAY.isoformat(), "last_session": session.isoformat() if session else None,
            "stale_current": stale,
            "companies_expected": len(m.spells), "current_members": len(current),
            "keys_expected": len(m.spells) + len(plain),
            "companies_matched": matched, "keys_matched": matched + len(plain) - len(plain_missing),
            "missing_current": missing_current, "missing_former": missing_former,
            "missing_plain": plain_missing, "mismatch": mismatch}


def live_view(root: Path, universe_file: Path, now: datetime | None = None) -> dict:
    """Load the evening view of the store's last session as `live_daily.StoreLoader` does. Returns
    {"session", "stocks", "members", "tradable", "dropped", "not_tradable", "no_bar"} or {"session", "error"};
    nothing is written. `not_tradable`: the members the live path holds back because their store key is not a
    ticker (audit 3, E-1); `no_bar`: the other members without a bar of that session. Neither is in `tradable`."""
    from kaibot.engine import live_daily
    from kaibot.ingest.daily_store import DailyStore

    try:
        b = DailyStore(Path(root) / "daily").bars("SPY")
    except (FileNotFoundError, OSError) as e:
        return {"session": None, "error": f"no daily store at {Path(root) / 'daily'} ({type(e).__name__})"}
    if not len(b):
        return {"session": None, "error": "the daily store has no SPY bar"}
    k = b["date"].iloc[-1]
    k = k.date() if hasattr(k, "date") else k
    now = now or datetime.now(UTC)
    ts = b["available_ts"].iloc[-1] if "available_ts" in b else None
    if ts is not None and ts == ts:  # judge the keys, not the clock: read as on the evening the bar is complete
        import pandas as pd

        t = pd.Timestamp(ts)
        t = t.tz_localize("UTC") if t.tzinfo is None else t
        now = max(now, t.to_pydatetime())
    loader = live_daily.StoreLoader(Path(root), Path(universe_file))
    try:
        data = loader(k, now)
    except live_daily.DataNotReady as e:
        return {"session": str(k), "error": str(e)}
    uni = live_daily.universe_counts(data)
    return {"session": str(k), "stocks": uni["stocks"], "members": uni["members"], "tradable": uni["tradable"],
            "dropped": dict(data.dropped), "not_tradable": uni["not_mapped"], "no_bar": uni["no_bar"]}


def check(root: Path, universe_file: Path = UNIVERSE, now: datetime | None = None) -> dict:
    import yaml

    from kaibot.ingest.daily_store import DailyStore

    cfg = yaml.safe_load(Path(universe_file).read_text())
    m = Membership.load(universe=Path(universe_file))
    try:
        keys = DailyStore(Path(root) / "daily").keys()
    except (FileNotFoundError, OSError):
        keys = []
    rep = key_report(m, keys, cfg, store_last_bar(Path(root) / "daily"))
    rep["store"] = str(Path(root) / "daily")
    rep["live"] = live_view(root, universe_file, now)
    rep["ok"], rep["verdict"] = verdict(rep)
    return rep


def verdict(rep: Mapping) -> tuple[bool, str]:
    live = rep["live"]
    if rep.get("mismatch") or "no matching store key" in str(live.get("error", "")):
        return False, f"FAIL: live path would stop (no orders) — {MISSING_KEYS}"
    if live.get("error"):
        return False, f"FAIL: live path would stop (no orders) — {live['error']}"
    if rep.get("stale_current") and not rep["missing_current"]:  # #845: a chosen key without the last session
        return False, (f"FAIL: live path would trade only {live['tradable']} stocks — "
                       f"{len(rep['stale_current'])} current members have no bar of {rep['last_session']} under "
                       "the key the view reads")
    if rep["missing_current"]:
        return False, (f"FAIL: live path would trade only {live['tradable']} stocks — "
                       f"{len(rep['missing_current'])} current members have no key in the store")
    held_back = not_tradable_line(live)
    return True, f"OK: live path would trade {live['tradable']} stocks" + (f"; {held_back}" if held_back else "")


def not_tradable_line(live: Mapping) -> str | None:
    """Audit 3, E-1: "M members not tradable yet: store key not mapped" (None: every member's key is a ticker)."""
    n = len(live.get("not_tradable") or [])
    return f"{n} member{'' if n == 1 else 's'} not tradable yet: store key not mapped" if n else None


def render(rep: Mapping) -> str:
    live = rep["live"]
    out = [f"Daily store: {rep['store']} (keys pinned to STORE_DAY {rep['store_day']}, #812)",
           f"Companies expected: {rep['companies_expected']} ({rep['current_members']} current members); "
           f"keys expected: {rep['keys_expected']}",
           f"Matched: {rep['companies_matched']} companies, {rep['keys_matched']} keys",
           f"Missing: {len(rep['missing_current'])} current members, {len(rep['missing_former'])} former members "
           "(former: the hole policy's no_bars, not an error), "
           f"{len(rep['missing_plain'])} ETF/SPY keys"]
    rows = [*rep["missing_current"], *rep["missing_former"]]
    for r in rows[:MAX_LISTED]:
        has = f"; the store has {', '.join(r['store_has'])}" if r["store_has"] else ""
        out.append(f"  - {r['company']}: expects {' or '.join(r['expects'])}{has}")
    if len(rows) > MAX_LISTED:
        out.append(f"  ... and {len(rows) - MAX_LISTED} more")
    for k in rep["missing_plain"]:
        out.append(f"  - {k} (plain key)")
    stale = rep.get("stale_current") or []
    if stale:  # #845
        out.append(f"Current members without a bar of {rep['last_session']} under the key the view reads: {len(stale)}")
        for r in stale[:MAX_LISTED]:
            out.append(f"  - {r['company']}: key {r['key']}, last bar {r['last_bar'] or 'none'}")
        if len(stale) > MAX_LISTED:
            out.append(f"  ... and {len(stale) - MAX_LISTED} more")
    if live.get("error"):
        out.append(f"Live view of {live.get('session')}: refused: {live['error']}")
    else:
        out.append(f"Live view of {live['session']}: {live['stocks']} stocks loaded, {live['members']} members that "
                   f"session, {live['tradable']} tradable (price, liquidity, member, not dropped), "
                   f"{len(live['dropped'])} dropped by the integrity gate")
        held_back = not_tradable_line(live)
        if held_back:
            names = live["not_tradable"]
            out.append(f"  {held_back} ({', '.join(names[:MAX_LISTED])}"
                       + (f", ... and {len(names) - MAX_LISTED} more" if len(names) > MAX_LISTED else "") + ")")
        if live.get("no_bar"):
            names = live["no_bar"]
            out.append(f"  {len(names)} member{'' if len(names) == 1 else 's'} with no bar of {live['session']} "
                       f"(not tradable: a series that stopped?): {', '.join(names[:MAX_LISTED])}"
                       + (f", ... and {len(names) - MAX_LISTED} more" if len(names) > MAX_LISTED else ""))
    out.append(rep["verdict"])
    return "\n".join(out)


def engine_warning(root: Path, universe_file: Path = UNIVERSE) -> dict | str:
    """For the engine's `--check`: the verdict as a warning line (never a FAILED line), or the summary numbers."""
    try:
        rep = check(root, universe_file)
    except Exception as e:  # a report only
        return f"WARNING: pit store check could not run: {str(e)[:160]}"
    if not rep["ok"]:
        return f"WARNING: {rep['verdict']} (run ./scripts/check_pit_store.sh)"
    live = rep["live"]
    return {"verdict": rep["verdict"], "companies_matched": rep["companies_matched"],
            "keys_matched": rep["keys_matched"], "keys_expected": rep["keys_expected"],
            # audit 3, E-1: `--check`'s line for the members the live path holds back (None: there is none)
            "not_tradable": not_tradable_line(live),
            **({"no_bar": list(live["no_bar"][:MAX_LISTED])} if live.get("no_bar") else {})}
