#!/usr/bin/env python3
"""Gate C tracking of the paper experiment, once a week (M26 ticket 12.5, #874; audit 3 S-2, D-19).

    .venv/bin/python scripts/tracking_report.py --fixture --out /tmp/t  # CI: the committed fixture, seconds

On the Mac it runs once a week through the research runner (ops/runner/queue.yaml `weekly:`, Monday New York time),
never by hand: the runner adds `--journal <engine checkout>/data/live/journal.sqlite` and
`--open-holdout 2026-11-30.trend_momentum.gate_c_tracking` (ops/runner/allowed.yaml), so each weekly run is one read
of that opening, logged in the runner checkout's data/holdout_access.jsonl, and the page comes back as the runner's
results pull request (docs/ops/research_runner.md, "Weekly jobs").

What it does:
1. reads the paper account's own record from a read-only copy of the engine journal (#1104): the `run` rows (pot,
   level, start) and `ledger_day` rows (each session's start and close equity) the engine wrote there (Supabase's
   `kaibot.run` and `kaibot.ledger_day` are replicas of those journal rows), and its `md_decision` entries (their
   target lists and, since #874, the universe each decision ranked). No Supabase key of any kind: under the runner's
   own macOS user (#837, `install_runner.sh --daemon`) its secrets folder holds none. The journal is
   `data/live/journal.sqlite`, opened read only and copied with SQLite's backup API; when that user cannot read it
   (#837 decision 2: `install_runner.sh --daemon` prints a WARNING), the copy the owner's daily job writes for it,
   `data/journal_share/journal.sqlite` (scripts/share_journal.py: group kaibot-trials, mode 640). Reading the paper
   record needs no hold-out opening: it is the experiment itself. Nothing found (no readable journal, no run, no
   `ledger_day` row, a record that does not start at the run's first session): the job FAILS before its hold-out read,
   so no read of the 13 is spent and no page is written. A run the standard rule at one level does not describe
   (R2-QUANT-4: a Custom profile, the market filter off, a level change) is no fault (R3-OPS-4): the job stops at the
   same place, says "NOT COMPARED" and why, and ends well (exit 0);
2. replays the same sessions through the engine's daily path with `SimBroker` (`engine.daily.run_daily`, the one
   decision core), from the run's first session, with its pot, level and the rule's exposure cap at that level, on
   the universe each session had (D-19: the 288 plain keys before the universe break, every point-in-time member
   after). That reads daily bars from inside the hold-out, so `holdout.enforce` requires the committed opening of
   purpose `gate_c_tracking` and logs every run as one read;
3. writes docs/research/results/tracking/<rule>.md and .json: per universe segment the daily difference in bp, its
   rolling-20 mean absolute value and the state of decision 15's stop rule 2; and the journalled target lists
   against the replay's, name by name (the replay must reproduce them, or it measures something else).

It places no order, changes no setting, logs no trial (a replay of a configuration already counted). The replay
fills near-close orders at the closing print; #1484 adds a second replay that fills them at the open of the
journalled send minute (cost model v2), shown beside it as information.

#1483 (from #1249 option A, audit 4 R-10): after the hold-out read, under the same opening (Product, 15 Dec 2026), it
also reads the minute bars the runner's data folder holds for the names and sessions the paper engine traded
(`bars_1m`, else `bars_1550`; nothing after the record's last session) and puts the realised slippage of the paper
fills on the page: against the 15:50 open, the send minute's open and cost model v2. It fetches no minute bar
itself; a name without minute files is named on the page.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from kaibot.engine import daily_report as dr  # noqa: E402
from kaibot.engine.daily import DailyData, decide_after_close, run_daily, sessions_window  # noqa: E402
from kaibot.engine.live_daily import FULL_INDEX  # noqa: E402
from kaibot.evaluation import holdout, tracking  # noqa: E402
from kaibot.risk.profiles import load_profiles, rule_exposure_pct  # noqa: E402
from kaibot.strategies import momentum as mom  # noqa: E402

RULE = "trend_momentum"
OUT = ROOT / "docs" / "research" / "results" / "tracking"
# D-19 (audit 3): the live rule ranked only the 288 plain keys until the #817 code reached the engine; the first
# decision on the fixed code is the first one with a recorded universe (#874) or, failing that, this session
KNOWN_BREAKS = ("2026-12-01",)


# ---------------------------------------------------------------- the paper record (read only)


SHARE = Path("journal_share") / "journal.sqlite"  # under the engine's data/: scripts/share_journal.py (#1104)


def journal_sources(journal: Path) -> list[Path]:
    """Where the engine journal is read from, in order: the journal itself, then the copy the owner's daily job
    shares with the runner's user (<engine data>/journal_share/journal.sqlite, #837 decision 2)."""
    share = journal.parent.parent / SHARE
    return [journal] if share == journal else [journal, share]


def copy_journal(sources: list[Path], dst: Path) -> tuple[Path | None, list[str]]:
    """Copy the first readable journal of `sources` to `dst` with SQLite's backup API, the source opened read only
    and never written. (the source used or None, one line per source that could not be read)."""
    why = []
    for src_path in sources:
        if not src_path.is_file():
            why.append(f"{src_path}: not there or not visible to this user")
            continue
        try:
            src = sqlite3.connect(f"file:{src_path}?mode=ro", uri=True)
            try:
                out = sqlite3.connect(dst)
                try:
                    src.backup(out)
                finally:
                    out.close()
            finally:
                src.close()
        except (sqlite3.Error, OSError) as e:
            why.append(f"{src_path}: {type(e).__name__}: {str(e)[:120]}")
            dst.unlink(missing_ok=True)
            continue
        return src_path, why
    return None, why


def of_run(j, rule: str, run: dict, kind: str) -> list[dict]:
    """R2-QUANT-4: the rule's entries of `kind` that belong to `run`. An entry with a `run_id` and no order names its
    run. An order's client id holds only the first 12 characters of the run id, which the runs of one journal share, so
    an order is also placed by the ledger's `run` entries (journalled when a run begins), else by its session."""
    from kaibot.engine.orders import run_of, run_tag

    begun = [(seq, str(b.get("run_id"))) for seq, _, _, b in j.entries(kinds=("run",))]
    first = next((seq for seq, rid in begun if rid == str(run["id"])), None)
    after = next((seq for seq, rid in begun if first is not None and seq > first and rid != str(run["id"])), None)

    def ours(seq: int, b: dict) -> bool:
        tag = run_of(b.get("coid"))
        if tag is None and b.get("run_id") is not None:
            return str(b["run_id"]) == str(run["id"])
        if tag is not None and tag != run_tag(run["id"]):
            return False
        if first is not None:
            return seq > first and (after is None or seq < after)
        day = str(b.get("session") or "")[:10]
        return not day or (str(run.get("started_on") or "") <= day <= str(run.get("ended_on") or "9999"))

    return [b for seq, _, _, b in j.entries(kinds=(kind,)) if b.get("strategy") == rule and ours(seq, b)]


def not_the_standard_rule(store, run: dict, days: list[dict]) -> str | None:
    """R2-QUANT-4: why the replay (the standard rule at one level, `replay`) does not describe this run, or None. The
    profile is read from the run's own `session_start` events, the levels from its `segment` rows. A journal that does
    not say what the profile is raises LookupError: a fault, not a run with its own rules (R3-OPS-4)."""
    if run.get("profile_id") is not None:
        starts = [e.get("payload") or {} for e in store.select("event", {"run_id": f"eq.{run['id']}",
                                                                         "type": "eq.session_start"})]
        starts = [b for b in starts if b.get("profile")]
        kinds = {str(b["profile"].get("kind")) for b in starts}
        if not kinds:
            raise LookupError(f"the journal does not say what its profile {run['profile_id']} is")
        if own := sorted(kinds - {"default", "guided", "flexible"}):
            return f"it follows its own rules ({', '.join(own)} profile {run['profile_id']}), not the standard rule"
        if any(b.get("market_filter") != "on" for b in starts):
            return f"its profile {run['profile_id']} trades without the market filter, the standard rule has it"
    segs = sorted(store.select("segment", {"run_id": f"eq.{run['id']}"}),
                  key=lambda x: (str(x.get("from_session")), int(x.get("id") or x.get("jseq") or 0)))
    held = []
    for d in days:
        at = [x["level"] for x in segs if str(x.get("from_session")) <= str(d["session"])]
        if at and at[-1] not in held:
            held.append(at[-1])
    if len(held) > 1:
        return f"its level changed ({' to '.join(held)}), and the replay has one level for all its sessions"
    if held and held[0] != run.get("level"):
        return f"its sessions were at the level {held[0]} and it is now at {run.get('level')}"
    return None


def execution_summary(j, rule: str, run: dict) -> dict:
    """Engine audit A2 E2: the run's orders measured (`evaluation.execution_quality`), from the open journal copy."""
    from kaibot.evaluation import execution_quality as eq

    intents, sends, decisions = (of_run(j, rule, run, k) for k in ("om_intent", "md_send", "md_decision"))
    mine = {str(b.get("coid")) for b in intents}
    states = [b for *_, b in j.entries(kinds=("om_state",)) if str(b.get("coid")) in mine]
    return eq.summarise(eq.order_records(intents, states, j.find("fill", strategy=rule), sends, decisions,
                                         of_run(j, rule, run, "md_sale_quotes")), sends, decisions)


def journal_record(journal: Path, rule: str, run_id: int | None = None) -> dict:
    """The paper record and the decisions, from ONE read-only copy of the engine journal (#1104):
    {"source", "run", "days", "decisions", "problem", "not_compared"}. `problem` is None when the record can be read,
    else the fault; `not_compared` says why a readable run cannot be set against the test, else None (R3-OPS-4: no
    fault). With either the caller stops before its hold-out read. The engine's file is never written."""
    from kaibot.engine.journal import Journal, live_store

    out: dict = {"source": None, "run": None, "days": [], "decisions": {}, "unfilled": [], "orders": [], "fills": [],
                 "unfilled_orders": [], "problem": None, "not_compared": None}
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "journal.sqlite"
        used, why = copy_journal(journal_sources(journal), copy)
        if used is None:
            out["problem"] = "no readable engine journal (" + "; ".join(why) + ")"
            return out
        out["source"] = used
        j = Journal(copy)
        try:
            store = live_store(j, None)  # remote None: every table is answered from the journal, nothing is sent
            q = {"order": "id.desc", "limit": "1"}
            if run_id is not None:
                q["id"] = f"eq.{run_id}"
            runs = store.select("run", q)
            if not runs:
                out["problem"] = f"no paper run in {used}" + (f" with id {run_id}" if run_id is not None else "")
                return out
            run = {k: runs[0].get(k) for k in ("id", "label", "level", "amount_usd", "started_on", "status")}
            days = [{k: d.get(k) for k in ("session", "start_equity", "close_equity")}
                    for d in store.select("ledger_day", {"run_id": f"eq.{run['id']}", "order": "session.asc"})]
            out["run"], out["days"] = run, days
            unknown = None
            try:
                why_not = not_the_standard_rule(store, runs[0], days)
            except LookupError as e:
                why_not, unknown = None, str(e)
            out["decisions"] = {b["session"]: b for b in of_run(j, rule, runs[0], "md_decision")
                                if b.get("target") is not None}
            # #1241: the sessions an order of the rule expired unfilled (one of the gap's causes)
            sent = of_run(j, rule, runs[0], "om_intent")
            # an order is its own run's, also when it was found expired after the next run began
            ids = {str(b.get("coid")) for b in sent}
            others = {str(b.get("coid")) for b in j.find("om_intent", strategy=rule)} - ids
            here = of_run(j, rule, runs[0], "md_unfilled")
            gone = [b for b in j.find("md_unfilled", strategy=rule)
                    if str(b.get("coid")) in ids or (str(b.get("coid")) not in others and b in here)]
            out["unfilled"] = sorted({str(b.get("session"))[:10] for b in gone if b.get("session")})
            # #1249 (R-10): the rule's orders and their fills, for the fill-quality table (no minute bars)
            out["unfilled_orders"] = gone
            out["orders"] = [{k: b.get(k) for k in ("coid", "symbol", "side", "qty", "session", "created", "purpose")}
                             for b in sent]
            mine = {str(o["coid"]) for o in out["orders"]}
            out["fills"] = [{k: b.get(k) for k in ("coid", "qty", "px", "ts")}
                            for b in j.find("fill", strategy=rule) if str(b.get("coid")) in mine]
            try:
                out["execution"] = execution_summary(j, rule, runs[0])
            except Exception as e:  # a measurement for one line of the page: never the reason the page is missing
                print(f"the orders' execution could not be measured: {type(e).__name__}: {str(e)[:160]}",
                      file=sys.stderr)
        finally:
            j.db.close()
    if not days:
        out["problem"] = f"run {run['id']}: no ledger_day row yet in {used}"
    elif why_not:
        out["not_compared"] = f"run {run['id']} cannot be set against the test: {why_not}"
    elif run.get("started_on") and str(days[0]["session"]) > str(run["started_on"]):
        # a journal begun after the run (a take-over copies no ledger_day rows): the replay would start from an
        # empty book against a live book that holds positions, which measures something else
        out["problem"] = (f"run {run['id']} started on {run['started_on']} but {used} holds its ledger_day rows "
                          f"only from {days[0]['session']}")
    elif unknown:
        out["problem"] = f"run {run['id']} cannot be set against the test: {unknown}"
    return out


def spy_returns(data) -> pd.Series | None:
    """R-15: SPY's return per session from the replay's own data (total return when the store has it, else the raw
    close over the previous one), the series the page sets the paper record against."""
    try:
        if getattr(data, "spy_tr", None) is not None:
            r = np.asarray(data.spy_tr, dtype=float)
        else:
            c = np.asarray(data.raw_c[:, data.spy], dtype=float)
            r = np.r_[np.nan, c[1:] / c[:-1] - 1.0]
    except (AttributeError, IndexError, TypeError):
        return None
    return pd.Series(r, index=pd.DatetimeIndex(np.asarray(data.dates, dtype="datetime64[ns]"))).dropna()


def journal_decisions(journal: Path, rule: str) -> dict[str, dict]:
    """session -> the md_decision body, from a read-only copy of the journal (the engine's file is never written)."""
    return journal_record(journal, rule)["decisions"]


# ---------------------------------------------------------------- the replay of the same sessions


def plain_key(key: str) -> bool:
    """A store key without an as-of date: one of the 288 keys the live view could rank before #817 (D-19)."""
    return "@" not in key


def replay(data: DailyData, rule: str, level: str, equity: float, first: str, last: str,
           breaks: list[pd.Timestamp], live_boundary: bool = False,
           send_minute: tuple[np.ndarray, np.ndarray] | None = None
           ) -> tuple[pd.Series, dict[str, dict], dict[str, int]]:
    """(daily returns, decision session -> target list as JSON, session -> universe size) of one continuous
    SimBroker account over the live sessions, each session on the universe it had: before the first break only
    plain keys are tradable.

    `live_boundary` (#874, first weekly run gate-c-tracking-2026-w49): the live loader's own boundary is applied to
    the whole view, as `live_daily.StoreLoader` does when `multi_day.live_universe` is not `full_index`:
    `tickers_only` (audit 3 E-1) takes every store key (SYMBOL@ASOF) out of the tradable set. Without it the replay
    of 1 Dec listed store keys the live view never ranks (87 names against the journal's 47).

    `send_minute` (#1484): (price, volume) arrays of `replay.fill_compare.send_minute_prices`. The near-close orders
    then fill at the journalled send minute's open (`run_daily(execution="at_1550")`, cost model v2, the judged 15:50
    runs' configuration; NaN: the closing print) instead of the closing print at cost model v1."""
    from kaibot.engine.live_daily import target_to_json, tickers_only

    i0, i1 = sessions_window(data, first, last)
    if breaks:
        cut = int(np.searchsorted(data.dates, np.datetime64(breaks[0].date(), "D"), side="left"))
        plain = np.array([plain_key(s) for s in data.symbols])
        data.ok[:cut, ~plain] = False  # D-19: not in the live view before the break
    if live_boundary:
        tickers_only(data)
    strategy = mom.VERSIONS[rule]
    extra: dict = {}
    if send_minute is not None:
        data = data.with_1550(*send_minute)  # a copy sharing the masks applied above
        extra = {"execution": "at_1550", "cost_model": "v2"}
    r = run_daily(strategy, data, load_profiles()[level], i0, i1, exposure_pct=rule_exposure_pct(rule, level),
                  equity0=equity, **extra)
    daily = pd.DataFrame(r.book.daily)
    ret = pd.Series((daily["pnl"] / daily["start"]).to_numpy(),
                    index=pd.DatetimeIndex(pd.to_datetime(daily["date"].astype(str))))
    targets, sizes = {}, {}
    for fill_i, tl in r.targets.items():
        session = str(data.dates[fill_i - 1]) if fill_i > 0 else str(data.dates[fill_i])
        targets[session] = target_to_json(tl)
        sizes[session] = int(data.ok[fill_i - 1, data.stocks].sum()) if fill_i > 0 else None
    return ret, targets, sizes


def wide_from(decisions: dict[str, dict]) -> str | None:
    """S6-30 (#1573): the first journalled decision session the live engine took on the full-index view
    (`md_decision.universe.universe == "full_index"`, `live_daily.decision_universe`), else None (every decision on
    the narrow view, tickers only)."""
    wide = sorted(s for s, b in decisions.items() if ((b or {}).get("universe") or {}).get("universe") == FULL_INDEX)
    return wide[0] if wide else None


def apply_live_boundary(data: DailyData, decisions: dict[str, dict], ms=None, sectors=None,
                        universe_sectors=None) -> dict:
    """S6-30 (#1573): the live loader's own boundary on the replay's view, session by session as the journal records
    it, so the replay and the acceptance check name a stock the way the journal does. Changes `data` in place.

    - Before the first full-index decision (`wide_from`; all of it when there is none): the narrow view, as
      `live_daily.StoreLoader` without `wide` (`tickers_only`, audit 3 E-1): a store key (SYMBOL@ASOF) is never
      tradable, never a member.
    - From it on: the wide view (#849, `live_daily.wide_boundary`): every key of a member (or of a company still
      trading) is renamed to its ticker on the view's last session (`widen`); a key left, or a member without a
      sector, is held back on every row (`tickers_only`). The renamed columns stay out of the tradable set on the
      rows before the switch, as they were out of the narrow live view then.

    The map is taken once, on the view's last session (the record's), where the live engine took it each evening:
    a ticker that changed inside the record is the one difference, and a held name the view then lacks is named by
    `decide_on_live_holdings`, never a KeyError. `ms`, `sectors`, `universe_sectors`: the membership, the
    company -> sector ETF map and the universe file's sectors (the live loader's; given in tests).
    {"wide_from", "renamed", "kept", "no_sector", "not_mapped"}."""
    from kaibot.engine.live_daily import tickers_only, widen

    first = wide_from(decisions)
    if first is None:
        info = tickers_only(data)
        return {"wide_from": None, "renamed": 0, "kept": {}, "no_sector": [], "not_mapped": info["not_mapped"]}
    wide = widen(data, ms, sectors or {}, universe_sectors or {})
    cut = int(np.searchsorted(data.dates, np.datetime64(first, "D"), side="left"))
    renamed = [data.col(t) for t in wide["ticker_key"]]
    if renamed and cut > 0:  # the narrow live view before the switch: these were keys, never tradable or members
        data.ok[:cut, renamed] = False
        if data.member is not None:
            data.member[:cut, renamed] = False
    info = tickers_only(data, wide["no_sector"])
    data.notes["ticker_key"] = dict(wide["ticker_key"])
    return {"wide_from": first, "renamed": len(renamed), "kept": dict(wide["kept"]),
            "no_sector": list(wide["no_sector"]), "not_mapped": info["not_mapped"]}


def live_boundary_inputs(universe_file: Path, data_dir: Path, today) -> tuple:
    """(membership, company -> sector ETF, universe file sectors) as `live_daily.StoreLoader` reads them for the wide
    view (D4-7: the membership in force on `today`, the record's last session)."""
    import yaml

    from kaibot.ingest.sp500_pit import Membership, read_sectors
    from kaibot.replay import multiday_core as mc

    ms = Membership.load(universe=universe_file, store=data_dir / "daily", today=today)
    return ms, read_sectors(), mc.universe_sectors(yaml.safe_load(universe_file.read_text()))


def decide_on_live_holdings(data: DailyData, rule: str, decisions: dict[str, dict],
                            skipped: dict[str, str] | None = None) -> dict[str, dict | None]:
    """#874: the acceptance check's replay side. For each journalled decision (session -> `md_decision` body), the
    decision core (`decide_after_close`, the one the live path calls) on the replay's view of that evening, with the
    book the journal says the live engine held then (`held`) and its fill session. The free-running replay keeps its
    own book: SimBroker fills every order at the close, so once the paper venue left an order unfilled (18 Nov 2026:
    23 of 30 market-on-close buys expired) its target lists differ by the names only one book holds, which is a fill
    difference and not the decision. Call it after `replay` on the same `data`, so the same universe masks apply.

    A held name the live engine itself found outside its view (`outside_view`, audit 3 E-2) is left out of the
    holdings and sold, as the live path does (`sold_outside`). A held name the live engine kept as it is
    (`features.kept_as_is`: a split in dispute, prices that failed the check) is out of the holdings and of the ranking
    while the rule decides, and kept after it, as the live path does (`kept_held`).

    S6-30 (#1573): a held name the replay's view has no
    column for, where the live view had one, is not looked up (it raised KeyError and stopped the job before any
    page was written): that session is not compared and is named in `skipped` (session -> why)."""
    from datetime import date as _date

    from kaibot.engine.live_daily import kept_held, sold_outside, target_to_json

    strategy = mom.VERSIONS[rule]
    out: dict[str, dict | None] = {}
    for session, body in sorted(decisions.items()):
        try:
            k = data.index_of(_date.fromisoformat(session))
            fill = _date.fromisoformat(str(body.get("fill_session") or ""))
        except (KeyError, ValueError):
            continue  # a session the view does not hold, or a record without its fill session: not compared
        outside = {str(s): str(w) for s, w in (body.get("outside_view") or {}).items()}
        kept = {str(s): str(w) for s, w in
                (((body.get("target") or {}).get("features") or {}).get("kept_as_is") or {}).items()}
        held = {str(s): float(q) for s, q in (body.get("held") or {}).items()
                if str(s) not in outside and str(s) not in kept}
        missing = sorted(s for s in held if s not in data._col)
        if missing:
            if skipped is not None:
                skipped[session] = ("the live book held " + ", ".join(missing) + ", which the replay's view has no "
                                    "column for")
            continue
        cols = [data.col(s) for s in kept if s in data._col]
        was = data.ok[k, cols].copy()
        data.ok[k, cols] = False
        try:
            tl = decide_after_close(strategy, data, k, fill, held)
        finally:
            data.ok[k, cols] = was
        out[session] = target_to_json(kept_held(sold_outside(tl, outside), kept))
    return out


MAX_REF_GAP = 0.05  # #1483: a minute open more than 5% from the fill is on another split basis


def fc_orders(rec: dict) -> list[dict]:
    """#1483: the rule's sent orders with their fills, from `journal_record` (`fill_compare.paper_orders`)."""
    from kaibot.replay import fill_compare as fc

    return fc.paper_orders(rec.get("orders") or [], rec.get("fills") or [])


def send_minute_inputs(orders: list[dict], data_dir: Path, end: str, data: DailyData
                       ) -> tuple[np.ndarray, np.ndarray, dict] | None:
    """#1484: (price, volume, notes) of the journalled send minutes for every name of `data` on the sessions the
    paper engine sent orders (`replay.fill_compare.send_minute_prices`), from the minute history up to `end`. Call it
    only after `holdout.enforce` (the same `gate_c_tracking` read). None without a paper order."""
    from kaibot.replay import fill_compare as fc

    if not orders:
        return None
    sessions = sorted({o["session"] for o in orders})
    names = [data.symbols[int(j)] for j in np.asarray(data.stocks, dtype=int)]
    open_at, _ = fc.minute_opens(data_dir, [(s, d) for s in names for d in sessions], end=end)
    return fc.send_minute_prices(data, orders, open_at)


def fill_slippage(orders: list[dict], data_dir: Path, end: str, data: DailyData | None = None) -> dict:
    """#1483 (from #1249 option A, audit 4 R-10): the paper fills' slippage per session against the 15:50 open, the
    send minute's open and cost model v2 (`replay.fill_compare`), from the minute history in `data_dir` (`bars_1m`,
    else `bars_1550`) up to `end`, the record's last session. Call it only after `holdout.enforce`: these minutes are
    inside the hold-out and are read under the job's `gate_c_tracking` opening (Product, 15 Dec 2026). `data` (the
    replay's daily view) gives v2 its point-in-time sigma and ADV; without it v2 prices at its floor bucket."""
    from datetime import date as _date

    from kaibot.replay import fill_compare as fc

    open_at, notes = fc.minute_opens(data_dir, [(o["symbol"], o["session"]) for o in orders], end=end)
    sigma = adv = None
    if data is not None:
        def _ij(sym: str, session: str) -> tuple[int, int] | None:
            try:
                return data.index_of(_date.fromisoformat(session)), data.col(sym)
            except (KeyError, ValueError):
                return None

        def sigma(sym: str, session: str) -> float:
            ij = _ij(sym, session)
            return data.sigma_at(*ij) if ij else float("nan")

        def adv(sym: str, session: str) -> float:
            ij = _ij(sym, session)
            return float(data.adv[ij[0] - 1, ij[1]]) if ij and ij[0] > 0 else float("nan")

    rows = fc.order_rows(orders, open_at, sigma=sigma, adv=adv, max_ref_gap=MAX_REF_GAP)
    return {"sessions": fc.session_table(rows), "coverage": fc.coverage(rows),
            "missing": notes["symbols_without_minutes"], "end": end}


def send_minute_section(live: pd.Series, rep: pd.Series, rep_send: pd.Series, notes: dict) -> dict:
    """#1484: the paper record against the replay at the journalled send minute, with the closing-print replay's
    daily differences and mean beside it (the stop rule stays judged on the latter)."""
    t = tracking.tracking(live, rep_send)
    c = tracking.tracking(live, rep)
    return {"tracking": t, "notes": notes, "close_mean_abs_bp": c["mean_abs_bp"], "close_dates": c["dates"],
            "close_daily_bp": c["daily_bp"]}


def decided_note(body: dict) -> str:
    """When the live engine decided (UTC, minute), and `late` when it was the catch-up of the next session."""
    at = str(body.get("decided_at") or "")[:16].replace("T", " ")
    return (f"{at} UTC" if at else "-") + (" (late)" if body.get("late") else "")


# ---------------------------------------------------------------- the page


def report(run: dict, live: pd.Series, rep: pd.Series, live_targets: dict, rep_targets: dict,
           breaks: list[pd.Timestamp], universe_of: dict[str, int | None], as_of: str, notes: list[str],
           checked_targets: dict | None = None, decided: dict[str, str] | None = None,
           decisions: dict | None = None, unfilled: list[str] | None = None,
           written: str | None = None, gaps: list[dict] | None = None, fills: list[dict] | None = None,
           spy: pd.Series | None = None, slippage: dict | None = None, send_minute: dict | None = None,
           at: datetime | None = None, execution: dict | None = None) -> dict:
    """`checked_targets` (#874): the replay's decisions on the journal's holdings (`decide_on_live_holdings`), the
    acceptance check; the free-running replay's lists (`rep_targets`) are shown beside it. Without it (the fixture)
    the free-running lists are the check."""
    parts = []
    for a, b in tracking.segments(live.index, breaks):
        seg = live[(live.index >= a) & (live.index <= b)]
        sizes = sorted({n for d, n in universe_of.items() if n is not None and a <= pd.Timestamp(d) <= b})
        uni = ("the 288 plain keys (before #817)" if breaks and b < breaks[0] else
               "every point-in-time member") + (f"; recorded sizes {sizes[0]} to {sizes[-1]}" if sizes else "")
        parts.append({"first": a.date().isoformat(), "last": b.date().isoformat(), "universe": uni,
                      "tracking": tracking.tracking(seg, rep)})
    free = tracking.compare_targets(live_targets, rep_targets)
    targets = tracking.compare_targets(live_targets, checked_targets) if checked_targets is not None else free
    # #1241 (audit 4 R-1): stop rule 2 on the whole record, every segment pooled, with the gap split by cause
    whole = tracking.tracking(live, rep)
    causes = tracking.session_causes(whole["dates"], targets, decisions or {}, unfilled or ())
    pooled = {"tracking": whole, "causes": tracking.cause_split(whole, causes), "session_causes": causes}
    active = tracking.active_vs_spy(live, spy) if spy is not None else None  # #1270 R-15
    at = at or utc_now()
    if early := tracking.not_there_yet(whole, at):  # #1972: no alarm
        notes = [f"{early[0].upper()}{early[1:]}.", *notes]
    if short := tracking.coverage_gap(whole, at):  # S6-31 (#1574): said at the top of the page, and by the alarm
        notes = [f"**Alarm: {short}.**", *notes]
    return {"rule": RULE, "run": run, "as_of": as_of, "written": written or at.date().isoformat(),
            "written_at": at.isoformat(timespec="seconds"),
            "pooled": {"stop_rule_2_fired": whole["stop_rule_2_fired"], "judged": whole["judged"],
                       "longest_breach": whole["longest_breach"], "mean_abs_bp": whole["mean_abs_bp"],
                       "sessions": whole["sessions"], "causes": pooled["causes"],
                       "missing_in_replay": whole["missing_in_replay"],  # S6-31: read by `tracking.alarm`
                       "session_causes": causes},
            "breaks": [b.date().isoformat() for b in breaks],
            "segments": parts, "targets": targets, "ledger_gaps": gaps or [],
            "fill_quality": fills, "execution": execution, "fill_slippage": slippage,
            "send_minute": send_minute, "active_vs_spy": active,
            "targets_free_run": free if checked_targets is not None else [], "notes": notes,
            "page": tracking.render(RULE, run, parts, targets, as_of, notes,
                                    free_run=free if checked_targets is not None else (), decided=decided,
                                    pooled=pooled, gaps=gaps or (), fills=fills, active=active,
                                    slippage=slippage, send_minute=send_minute, execution=execution)}


def utc_now() -> datetime:
    return datetime.now(UTC)


def main(argv: list[str] | None = None) -> dict:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--env", help=argparse.SUPPRESS)  # #1104: not read any more (no Supabase key of any kind)
    ap.add_argument("--data", default=str(ROOT / "data"))
    ap.add_argument("--journal", default=None, help="the engine journal (default: <data>/live/journal.sqlite)")
    ap.add_argument("--run-id", type=int, default=None, help="default: the newest paper run")
    ap.add_argument("--universe-file", default=str(ROOT / "config" / "universe_history.yaml"))
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--fixture", action="store_true", help="CI: the committed fixture and a synthetic record")
    holdout.add_argument(ap)
    a = ap.parse_args(argv)
    data_dir = Path(a.data)
    notes: list[str] = []
    execution = None
    if a.fixture:
        market, _ = dr.load_fixture()
        data = DailyData.from_market(market)
        first, last = str(data.dates[-60]), str(data.dates[-1])
        run = {"id": 0, "label": "fixture", "level": "aggressive", "amount_usd": 95_000, "started_on": first}
        rep0, tg0, _ = replay(DailyData.from_market(market), RULE, run["level"], 95_000.0, first, last, [])
        noise = np.random.default_rng(874).normal(0, 0.0002, rep0.size)
        live = rep0 + noise  # a record that tracks its replay to about 2 bp a day
        live_targets = dict(tg0)
        decisions = {}
        unfilled: list[str] = []
        gaps = []
        fills = None
        slippage = None
        sm_prices = None
    else:
        # #1104: everything the job needs from the paper account, read (and checked) BEFORE the hold-out read below
        rec = journal_record(Path(a.journal or data_dir / "live" / "journal.sqlite"), RULE, a.run_id)
        if rec["problem"]:
            sys.exit(f"the paper record cannot be read: {rec['problem']}. No hold-out read was spent; no page "
                     "was written")
        if rec.get("not_compared"):  # R3-OPS-4: nothing is wrong, so the job is not a failed one
            print(f"NOT COMPARED: {rec['not_compared']}. This is no fault: the next run on the standard rule is "
                  "compared again. No hold-out read was spent; no page was written, the last page stays as it is")
            return {"not_compared": rec["not_compared"]}
        execution = rec.get("execution")
        run, days, decisions, unfilled = rec["run"], rec["days"], rec["decisions"], rec.get("unfilled") or []
        live = tracking.live_returns(days)  # #1250: a session after a missing ledger row is NaN, never differenced
        gaps = tracking.ledger_gaps(days)
        fills = tracking.fill_quality(rec.get("orders") or [], rec.get("fills") or [], rec.get("unfilled_orders") or [])
        first, last = live.index[0].date().isoformat(), live.index[-1].date().isoformat()
        live_targets = {s: b["target"] for s, b in decisions.items()}
        if rec["source"].parent.name == SHARE.parent.name:
            age = datetime.now(UTC) - datetime.fromtimestamp(rec["source"].stat().st_mtime, UTC)
            notes.append(f"Read from the daily journal copy {SHARE} ({age.total_seconds() / 3600:.0f} h old): the "
                         "runner's user cannot read the engine's journal itself (#837 decision 2).")
        if not decisions:
            notes.append("No md_decision entry was found in the journal: the target lists are not compared.")
        if (day := tracking.prices_awaited(data_dir / "daily", utc_now())) and day.isoformat() <= last:  # #1972
            sys.exit(f"the prices of {day} are not there yet (they come with the night's refresh). No hold-out read "
                     "was spent; no page was written")
        # the replay reads the hold-out's daily bars: one logged read under the committed gate_c_tracking opening
        holdout.enforce(script=__file__, end=None, rule=RULE, opening=a.open_holdout, data=data_dir)
        market, _ = dr.load_store(data_dir, Path(a.universe_file), "pit", "2016-01-04", last)
        data = DailyData.from_market(market)
        # S6-30 (#1573): the live view's boundary, session by session as the journal records it (tickers only, then
        # the full index's ticker names), before anything looks a journalled name up in the view
        wide_inputs = (live_boundary_inputs(Path(a.universe_file), data_dir, date.fromisoformat(last))
                       if wide_from(decisions) else (None, None, None))
        boundary = apply_live_boundary(data, decisions, *wide_inputs)
        if boundary["wide_from"]:
            notes.append(f"The live universe is the full index (#849) from the decision of {boundary['wide_from']}: "
                         f"the replay names {boundary['renamed']} store keys by their tickers from then on, as the "
                         "live view does, and trades none of them before.")
        # #1483: the paper fills' slippage, from the minute bars of the traded sessions (same hold-out read)
        slippage = fill_slippage(fc_orders(rec), data_dir, last, data)
        # #1484: the same minute history at the journalled send minutes, for the second replay below
        sm_prices = send_minute_inputs(fc_orders(rec), data_dir, last, data)
    universe_of = {s: (b.get("universe") or {}).get("tradable") for s, b in decisions.items()}
    breaks = tracking.universe_breaks(universe_of, () if a.fixture else KNOWN_BREAKS)
    rep, rep_targets, _ = replay(data, RULE, run["level"], float(run["amount_usd"]), first, last,
                                 breaks) if not a.fixture else (rep0, tg0, {})
    send_minute = None
    if sm_prices is not None:  # #1484: a second replay, at the journalled send minute (information, not the stop rule)
        rep_send, _, _ = replay(data, RULE, run["level"], float(run["amount_usd"]), first, last, breaks,
                                send_minute=sm_prices[:2])
        send_minute = send_minute_section(live, rep, rep_send, sm_prices[2])
    # #874: the check proper: the same view with the journal's holdings (after `replay`: the same universe masks)
    skipped: dict[str, str] = {}
    checked = decide_on_live_holdings(data, RULE, decisions, skipped) if decisions else None
    notes += [f"Decision {s} is not compared: {why} (S6-30)." for s, why in sorted(skipped.items())]
    as_of = live.index[-1].date().isoformat()
    res = report(run, live, rep, live_targets, rep_targets, breaks, universe_of, as_of, notes, checked_targets=checked,
                 decided={s: decided_note(b) for s, b in decisions.items()}, decisions=decisions,
                 unfilled=unfilled, gaps=gaps, fills=fills, spy=spy_returns(data), slippage=slippage,
                 send_minute=send_minute, execution=execution)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{RULE}.md").write_text(res["page"])
    (out / f"{RULE}.json").write_text(json.dumps({k: v for k, v in res.items() if k != "page"}, indent=1,
                                                 default=str) + "\n")
    print(res["page"])
    print(f"wrote {out / RULE}.md and .json at {datetime.now(UTC).isoformat(timespec='seconds')}")
    short = tracking.coverage_gap(res["pooled"], datetime.fromisoformat(res["written_at"]))
    if short:  # S6-31 (#1574): the page is written (and carries the alarm), but the run is not "ok"
        sys.exit(f"the replay does not cover the paper record: {short}")
    return res


if __name__ == "__main__":
    main()
