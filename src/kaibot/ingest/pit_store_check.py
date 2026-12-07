"""Does the Mac's daily store hold the point-in-time keys the live daily path reads (#812)? Read-only.

`./scripts/check_pit_store.sh` (scripts/check_pit_store.py) runs `check()` and prints `render()`. It loads the view
the way the live daily path does (`engine/live_daily.StoreLoader`, mode "pit": `daily_report.load_store` with the
live integrity gate), for the last session the store holds, and compares the store's keys with the keys
`sp500_pit.Membership.keys()` names: since #846 the store's own key of each company (its manifest keys.csv, or its
files when it has no manifest yet), and for a company the store holds no key of, the key a first fetch writes.

No network, no writes, no broker: the store's parquet files and the committed membership data are only read.

The last line is one of
  OK: live path would trade N stocks
  OK: live path would trade N stocks; M members not tradable yet: store key not mapped
  FAIL: live path would stop (no orders) — <the loader's reason>  (whatever makes the loader refuse the view)
  FAIL: live path would trade only N stocks — K current members have no key in the store
  FAIL: live path would trade only N stocks — K current members have no bar of <session> under the key the view reads

Audit 3, E-1: N counts only stocks the live path can name at the broker. A current index member the store holds
under a SYMBOL@ASOF key is not tradable until that key is mapped to its ticker (the live loader holds it back,
`engine/live_daily.tickers_only`): it is counted apart ("M members not tradable yet: store key not mapped"), never in
N. The report also lists the members that have no bar of the last session (a series that stopped): not in N either.

#843 (audit 3, T-1): every run also prints the universe guard's line, the same counts the engine's daily-data check
`universe_incomplete` takes before every buy (`ingest/universe_guard.store_coverage`, from the key names alone):
  Universe guard (#843): C companies, M current members, W with a key, K missing; buys allowed
  Universe guard (#843): ...; refuses every buy: <why>
and a refusal is a FAIL ("live path would block every buy"), so a store the guard would refuse never reads OK.

The last FAIL line is #845 (audit 3, D-3): a current member whose chosen key (`Membership.choose_key`, by the
stored bars) lacks the store's last session is not tradable that evening and is named with its key and last bar: a
ticker the vendor retired (BK for BNY), a refresh that did not reach the key, or a stock without a trade that day.
#847 (audit 3, D-4/E-8): every run prints the S&P 500 change log's age, the day the engine starts warning (45 days)
and the day `universe_stale` blocks every buy (95 days); from that day on the check FAILs too.
Every current member the store holds two or more keys of is listed with the key the view reads and the others, each
with its last bar ("BNY: reads BNY@2026-11-05 (last bar ...), not BK (last bar 2026-05-20)"): the production check
of #845 in one run.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from kaibot.ingest.sp500_pit import UNIVERSE, Membership, store_last_bar

MAX_LISTED = 20


def key_report(m: Membership, store_keys: Iterable[str], cfg: Mapping, last_bar=None, holes=()) -> dict:
    """Expected, matched and missing keys of the pit view against the store's keys (pure, no I/O of its own).

    `last_bar` (key -> the date of its last stored bar, `sp500_pit.store_last_bar`; #845): with it the report also
    names the store's last session (the market key's last bar) and `stale_current`, the current members whose chosen
    key has no bar of that session, each with the key and its last bar. A company counts as matched when the store
    holds a key with bars that denotes it, whatever its as-of date (#846); `holes`: the store's hole markers, so a
    missing member whose key was asked and came back empty is said to be that."""
    have = set(store_keys)
    plain = [*cfg["sectors"], cfg["market"]]
    current = m.current()
    session = last_bar(cfg["market"]) if last_bar is not None and cfg["market"] in have else None
    # #846: the key the view reads for each company: the store's own (whatever its as-of date), by the stored bars
    chosen = m.choose_keys(have, last_bar, session)
    missing_current: list[dict] = []
    missing_former: list[dict] = []
    for c in m.spells:
        if c in chosen:
            continue
        row = {"company": c, "expects": m.keys(c), "hole": sorted(set(m.keys(c)) & set(holes))}
        (missing_current if c in current else missing_former).append(row)
    matched = len(chosen)
    plain_missing = [k for k in plain if k not in have]
    # #845: every current member the store holds more than one key of, with the key the view reads and the others
    two_keys: list[dict] = []
    if last_bar is not None:
        named = m.named_in(have)
        for c in sorted(current):
            keys = m.candidates(c, have, named)
            if len(keys) > 1 and c in chosen:
                bars = {k: last_bar(k) for k in keys}
                two_keys.append({"company": c, "key": chosen[c],
                                 "last_bar": bars[chosen[c]].isoformat() if bars[chosen[c]] else None,
                                 "others": [{"key": k, "last_bar": bars[k].isoformat() if bars[k] else None}
                                            for k in keys if k != chosen[c]]})
    stale: list[dict] = []
    if session is not None:
        for c in sorted(current):
            k = chosen.get(c)
            got = last_bar(k) if k is not None else session  # no key at all: already in missing_current
            if got is None or got < session:
                stale.append({"company": c, "key": k, "last_bar": got.isoformat() if got else None})
    return {"last_session": session.isoformat() if session else None, "stale_current": stale,
            "two_keys": two_keys,
            "companies_expected": len(m.spells), "current_members": len(current),
            "keys_expected": len(m.spells) + len(plain),
            "companies_matched": matched, "keys_matched": matched + len(plain) - len(plain_missing),
            "missing_current": missing_current, "missing_former": missing_former,
            "missing_plain": plain_missing,
            # #846: a key under another as-of date is read, not refused; the field stays for readers of the report
            "mismatch": None}


def wide_default() -> bool:
    """#849: the live universe the engine of this checkout would trade (config/profiles.yaml
    `multi_day.live_universe`): True for the full index."""
    from kaibot.risk.profiles import live_universe

    return live_universe() == "full_index"


def live_view(root: Path, universe_file: Path, now: datetime | None = None, wide: bool | None = None) -> dict:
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
    wide = wide_default() if wide is None else bool(wide)
    loader = live_daily.StoreLoader(Path(root), Path(universe_file), wide=wide)
    try:
        data = loader(k, now)
    except live_daily.DataNotReady as e:
        return {"session": str(k), "error": str(e), "universe": "full_index" if wide else "tickers"}
    uni = live_daily.universe_counts(data)
    out = {"session": str(k), "stocks": uni["stocks"], "members": uni["members"], "tradable": uni["tradable"],
           "dropped": dict(data.dropped), "not_tradable": uni["not_mapped"], "no_bar": uni["no_bar"],
           "universe": "full_index" if wide else "tickers"}
    if wide:  # #849: how many keys the view trades under their tickers, and what it holds back for want of a sector
        info = data.notes.get("live_universe") or {}
        out.update(mapped=int(info.get("mapped") or 0), no_sector=list(uni["no_sector"]))
    return out


def check(root: Path, universe_file: Path = UNIVERSE, now: datetime | None = None,
          changes: Path | None = None, wide: bool | None = None) -> dict:
    import yaml

    from kaibot.ingest.daily_store import DailyStore

    cfg = yaml.safe_load(Path(universe_file).read_text())
    from kaibot.ingest.alpaca_history import ET
    from kaibot.ingest.daily_bars import hole_keys, named_keys, read_manifest

    store = Path(root) / "daily"
    # the membership in force on the check's own day (`now`), not the machine's: a change-log row dated after `now`
    # is not in force yet (#846), the same day the rest of the report reads
    today = (now or datetime.now(UTC)).astimezone(ET).date()
    m = Membership.load(universe=Path(universe_file), today=today, store=store if store.is_dir() else None)
    try:
        keys = DailyStore(store).keys()
    except (FileNotFoundError, OSError):
        keys = []
    rep = key_report(m, keys, cfg, store_last_bar(store), hole_keys(store) if store.is_dir() else ())
    rep["store"] = str(store)
    listed = {r["key"] for r in read_manifest(store)} if store.is_dir() else set()
    rep["manifest"] = {"rows": len(listed), "unlisted": len(set(named_keys(store)) - listed) if store.is_dir() else 0}
    rep["fetch_marker"] = fetch_marker(store)
    rep["live"] = live_view(root, universe_file, now, wide)
    rep["universe_guard"] = guard(store, Path(universe_file), now)
    rep["change_log"] = change_log(changes, now)
    rep["ok"], rep["verdict"] = verdict(rep)
    return rep


def fetch_marker(store: Path) -> dict:
    """#848 (audit 3, 10C.6) for #849: the store's "fetch complete" marker as the live loader reads it
    (`daily_bars.read_complete`): {"path", "state": "present" | "missing" | "unreadable", "through", "keys",
    "finished_at"}. Read-only. The full-index view (#849) refuses a store without it; the report says so by name."""
    from kaibot.ingest.daily_bars import complete_path, read_complete

    doc = read_complete(store)
    out = {"path": str(complete_path(store))}
    if doc is None:
        return {**out, "state": "missing"}
    if not doc.get("through"):
        return {**out, "state": "unreadable"}
    return {**out, "state": "present", "through": str(doc["through"]), "keys": doc.get("keys"),
            "finished_at": doc.get("finished_at")}


def marker_line(m: Mapping | None) -> str:
    """The report's line for the fetch marker (#848)."""
    if not m:
        return ""
    if m.get("state") == "present":
        return (f"Fetch marker (#848): {m['path']} through {m['through']}, {m.get('keys')} keys, finished "
                f"{m.get('finished_at')}")
    if m.get("state") == "unreadable":
        return f"Fetch marker (#848): {m['path']} cannot be read (the loader then says not ready)"
    return (f"Fetch marker (#848): none at {m['path']} (no full ./scripts/fetch_daily.sh run has finished since #848; "
            "the full-index view refuses this store)")


def guard(store: Path, universe_file: Path, now: datetime | None = None) -> dict:
    """#843 (audit 3, T-1): the universe guard on this store, as the engine's daily-data check `universe_incomplete`
    computes it (`universe_guard.store_coverage` with the committed membership on the New York day of `now`), and
    its refusal (None: buys allowed). {"error": ...} when the membership or the store cannot be read: the engine's
    check then fails closed (`checks_failed`), and so does this report."""
    from kaibot.ingest import universe_guard as ug
    from kaibot.ingest.alpaca_history import ET

    today = (now or datetime.now(UTC)).astimezone(ET).date()
    try:
        cov = ug.store_coverage(store, universe_file, today=today)
    except Exception as e:  # a report: the engine's check fails closed on the same error
        return {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    return {**cov, "refusal": ug.refusal(cov)}


def change_log(changes: Path | None = None, now: datetime | None = None) -> dict:
    """#847 (audit 3, D-4/E-8): the S&P 500 change log's age and the days its check turns: the engine announces the
    expiry (`calendar_expiring`, calendar `sp500_change_log`) from UNIVERSE_WARN_DAYS (45) of age and
    `universe_stale` blocks every buy from UNIVERSE_BLOCK_DAYS (95). {"newest", "age_days", "warn_from",
    "blocks_from", "state": "ok" | "warning" | "blocked"}, or {"error"} when the log cannot be read."""
    from kaibot.ingest import entry_checks as ec
    from kaibot.ingest.alpaca_history import ET
    from kaibot.ingest.sp500_pit import CHANGES

    path = Path(changes or CHANGES)
    today = (now or datetime.now(UTC)).astimezone(ET).date()
    try:
        exp = ec.change_log_expiry(path)
    except OSError as e:
        return {"path": str(path), "error": f"{type(e).__name__}: {str(e)[:200]}"}
    if exp is None:
        return {"path": str(path), "error": "the change log has no dated row"}
    blocks, newest = exp
    warn = newest + timedelta(days=ec.UNIVERSE_WARN_DAYS)
    state = "blocked" if today >= blocks else "warning" if today >= warn else "ok"
    return {"path": str(path), "newest": newest.isoformat(), "age_days": (today - newest).days,
            "warn_from": warn.isoformat(), "blocks_from": blocks.isoformat(), "state": state}


def change_log_line(c: Mapping | None) -> str | None:
    """#847: "S&P 500 change log (#847): newest change D, N days old; the engine warns from W, buys are blocked from
    B" (and what holds today). None for a report written before #847."""
    if not c:
        return None
    if c.get("error"):
        return f"S&P 500 change log (#847): cannot be read ({c['error']}); universe_stale blocks every buy"
    tail = {"ok": "ok", "warning": "WARNING: expiring (calendar_expiring at every session start)",
            "blocked": "BLOCKED: universe_stale blocks every buy"}[c["state"]]
    return (f"S&P 500 change log (#847): newest change {c['newest']}, {c['age_days']} days old; the engine warns from "
            f"{c['warn_from']}, buys are blocked from {c['blocks_from']}: {tail}. An index change is entered as a "
            "release step (docs/ops/pit_universe.md)")


def guard_line(g: Mapping | None) -> str | None:
    """#843: "Universe guard (#843): C companies, M current members, W with a key, K missing; buys allowed" (or why it
    refuses). None for a report written before #843."""
    if not g:
        return None
    if g.get("error"):
        return f"Universe guard (#843): could not run ({g['error']}); the engine's check fails closed"
    head = (f"Universe guard (#843): {g['companies']} companies, {g['current']} current members, {g['with_key']} with "
            f"a key, {len(g['missing'])} missing")
    if g.get("refusal"):
        return f"{head}; refuses every buy: {g['refusal']}"
    names = ", ".join(g["missing"][:MAX_LISTED])
    return f"{head}{f' ({names})' if names else ''}; buys allowed"


def verdict(rep: Mapping) -> tuple[bool, str]:
    live = rep["live"]
    if live.get("error"):
        return False, f"FAIL: live path would stop (no orders) — {live['error']}"
    g = rep.get("universe_guard") or {}
    if g.get("error") or g.get("refusal"):  # #843: what the engine's universe_incomplete check would do tonight
        return False, ("FAIL: live path would block every buy — universe guard "
                       + (f"could not run: {g['error']}" if g.get("error") else f"refuses: {g['refusal']}"))
    c = rep.get("change_log") or {}
    if c.get("error") or c.get("state") == "blocked":  # #847: what universe_stale does to every buy tonight
        return False, ("FAIL: live path would block every buy — the S&P 500 change log "
                       + (f"cannot be read: {c['error']}" if c.get("error") else
                          f"is {c['age_days']} days old (newest change {c['newest']}; blocked from "
                          f"{c['blocks_from']})"))
    if rep.get("stale_current") and not rep["missing_current"]:  # #845: a chosen key without the last session
        return False, (f"FAIL: live path would trade only {live['tradable']} stocks — "
                       f"{len(rep['stale_current'])} current members have no bar of {rep['last_session']} under "
                       "the key the view reads")
    if rep["missing_current"]:
        return False, (f"FAIL: live path would trade only {live['tradable']} stocks — "
                       f"{len(rep['missing_current'])} current members have no key in the store")
    held_back = not_tradable_line(live)
    if live.get("no_sector"):  # #849: a wide view's member without a sector is held back: said in the verdict
        n = len(live["no_sector"])
        held_back = "; ".join(x for x in (held_back, f"{n} member{'' if n == 1 else 's'} not tradable: no sector")
                              if x)
    return True, f"OK: live path would trade {live['tradable']} stocks" + (f"; {held_back}" if held_back else "")


def complete(rep: Mapping) -> tuple[bool, str]:
    """#844 (audit 3, D-2): is every key the membership names in the store, with bars (the done-when "726 of 726
    keys")? The verdict above lets a former member without bars (the hole policy's no_bars) and a missing sector ETF
    pass, because the live path loads without them; `--complete` asks for all of them. (ok, the "Keys: ..." line)."""
    have, want = int(rep["keys_matched"]), int(rep["keys_expected"])
    if have >= want:
        return True, f"Keys: {have} of {want} (complete)"
    gaps = [f"{len(rep['missing_current'])} current members", f"{len(rep['missing_former'])} former members",
            f"{len(rep['missing_plain'])} ETF/SPY keys"]
    return False, f"Keys: {have} of {want} (incomplete: missing {', '.join(gaps)})"


def manifest_whole(rep: Mapping) -> tuple[bool, str]:
    """#846 (audit 3, D-5/D-6): does the store name its keys? True when its manifest keys.csv lists every key the store
    holds (bars or a hole marker), so the key of each company is read from the manifest, never recomputed. For
    `--manifest`: (ok, the line that says why not)."""
    man = rep.get("manifest") or {"rows": 0, "unlisted": 0}
    if not man["rows"]:
        return False, ("Manifest: the store has no keys.csv yet (a download writes it; ./scripts/fetch_daily.sh "
                       "--write-manifest writes it once)")
    if man["unlisted"]:
        return False, (f"Manifest: keys.csv lists {man['rows']} keys, {man['unlisted']} keys of the store are not in "
                       "it yet (the next download, or --write-manifest, adds them)")
    return True, f"Manifest: keys.csv lists all {man['rows']} keys of the store"


def not_tradable_line(live: Mapping) -> str | None:
    """Audit 3, E-1: "M members not tradable yet: store key not mapped" (None: every member's key is a ticker)."""
    n = len(live.get("not_tradable") or [])
    return f"{n} member{'' if n == 1 else 's'} not tradable yet: store key not mapped" if n else None


def render(rep: Mapping) -> str:
    live = rep["live"]
    man = rep.get("manifest") or {"rows": 0, "unlisted": 0}
    if man["rows"] and not man["unlisted"]:
        named = f"keys named by the store's manifest keys.csv, {man['rows']} rows"
    elif man["rows"]:
        named = (f"keys named by the store's manifest keys.csv, {man['rows']} rows, and {man['unlisted']} keys it "
                 "does not list yet")
    else:
        named = ("keys named by the store's files: it has no manifest yet; ./scripts/fetch_daily.sh "
                 "--write-manifest writes it once, read-only towards the bars")
    out = [f"Daily store: {rep['store']} ({named}; #846)",
           f"Companies expected: {rep['companies_expected']} ({rep['current_members']} current members); "
           f"keys expected: {rep['keys_expected']}",
           f"Matched: {rep['companies_matched']} companies, {rep['keys_matched']} keys",
           f"Missing: {len(rep['missing_current'])} current members, {len(rep['missing_former'])} former members "
           "(former: the hole policy's no_bars, not an error), "
           f"{len(rep['missing_plain'])} ETF/SPY keys"]
    ml = marker_line(rep.get("fetch_marker"))
    if ml:  # #848/#849: the marker the full-index view needs, by name
        out.append(ml)
    gl = guard_line(rep.get("universe_guard"))
    if gl:  # #843: the engine's buy guard, in the same numbers as the heartbeat's multi_day.data_checks.universe
        out.append(gl)
    rows = [*rep["missing_current"], *rep["missing_former"]]
    for r in rows[:MAX_LISTED]:
        if r.get("hole"):
            out.append(f"  - {r['company']}: its key {' or '.join(r['hole'])} is a hole in the store (holes.csv says "
                       "why; --retry-holes asks again, a renamed ticker needs its row in ticker_map.csv)")
        else:
            out.append(f"  - {r['company']}: no key in the store; a first fetch asks {' or '.join(r['expects'])}")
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
    two = rep.get("two_keys") or []
    if two:  # #845: which key each renamed member is read from, so one run shows BNY read from BNY@..., not BK
        out.append(f"Current members with more than one key in the store: {len(two)} (the view reads the key that "
                   "reaches furthest; #845)")
        for r in two[:MAX_LISTED]:
            others = "; ".join(f"{o['key']} (last bar {o['last_bar'] or 'none'})" for o in r["others"])
            out.append(f"  - {r['company']}: reads {r['key']} (last bar {r['last_bar'] or 'none'}), not {others}")
        if len(two) > MAX_LISTED:
            out.append(f"  ... and {len(two) - MAX_LISTED} more")
    if live.get("error"):
        out.append(f"Live view of {live.get('session')}: refused: {live['error']}")
    else:
        out.append(f"Live view of {live['session']}: {live['stocks']} stocks loaded, {live['members']} members that "
                   f"session, {live['tradable']} tradable (price, liquidity, member, not dropped), "
                   f"{len(live['dropped'])} dropped by the integrity gate")
        if live.get("universe") == "full_index":  # #849
            out.append(f"  Live universe: the full index (#849): {live.get('mapped', 0)} store keys traded under "
                       "their tickers")
        if live.get("no_sector"):
            names = live["no_sector"]
            out.append(f"  {len(names)} member{'' if len(names) == 1 else 's'} not tradable: no sector (add to "
                       f"src/kaibot/ingest/sp500/sectors.csv): {', '.join(names[:MAX_LISTED])}"
                       + (f", ... and {len(names) - MAX_LISTED} more" if len(names) > MAX_LISTED else ""))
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
    cl = change_log_line(rep.get("change_log"))
    if cl:  # #847: the change log's age and the days the engine warns and blocks
        out.append(cl)
    out.append(complete(rep)[1])  # #844: the done-when's count, on every run (`--complete` makes it the verdict)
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
