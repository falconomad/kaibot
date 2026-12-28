"""E26-2 (audit 6, #1534): a takeover with a fresh journal imports the multi-day book.

The live engine's book (the ledger's sleeves and cash, the book's peak, the book end) lives in its journal. A new
journal (a standby, a new machine, the cloud move of M20: docs/ops/ledger.md "Taking over") copies the active run
from Supabase (`JournalStore.bootstrap`); before this module it copied none of the book, so the new engine held the
run's stocks as foreign shares: no rule exit, a drawdown stop that measured an empty book, a "Flatten and stop" that
sold nothing.

What Supabase holds of the book, written by the old engine at every close (engine/bookkeeping.py `_close_ledger`,
corrected by the official closes):

- `ledger_day`: one row per closed session (start and close equity, cash, invested, the day's results);
- `ledger_position`: one row per sleeve and session (shares, average cost, the close mark, opened session);
- `halt` `book_drawdown`: the book's end (bootstrap copies the run's halts);
- the engine's last heartbeat: `multi_day.book_line` (the book's journalled peak and its time);
- one `multi_day_close_state` event per close (R2-ENGINE-2, `close_state`): what each holding was already sold in
  part for, its origin (a spin-off's shares), a merger's carried prices, and the finished sales. Without one (the
  last close was made by an older release) `_from_fills` rebuilds what the `multi_day_fill` events show; a holding
  they do not explain counts as already sold in part, so a half stop never sells a second half.

`plan` turns them into the ledger entries a new journal books (`Bookkeeping._import_book`): the run as of its last
closed session (closes, cash, the sleeves at their marks) plus the peak and the book end. It is pure: no clock, no
broker, no database. `differences` compares the imported shares with the broker's; any difference blocks buys
(the start-up reconciliation, as for every start) until the book matches the broker or the owner accepts it. Exits,
the book's stop and "Flatten and stop" act on the imported sleeves from the first tick.

Not imported (each fails closed or is decided again): fills after the last close (a takeover during the session
after the old engine traded: the share check names them), the order manager's records (the venue's open orders on
held stocks are the engine's own; a decision is taken again from the daily bars), accepted reconcile differences
(accept again), an unconfirmed book breach (two new checks), a dividend accrued and not yet paid.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from kaibot.engine.ledger import PART_SALES, Book, Ledger
from kaibot.engine.store import StoreError, read_all

_NY = ZoneInfo("America/New_York")
QTY_TOL = 1e-6
STATE_EVENT, FILL_EVENT = "multi_day_close_state", "multi_day_fill"
EVENTS = f"in.({STATE_EVENT},{FILL_EVENT})"


class HoldingsMissing(StoreError):
    """The last close is in Supabase without all of its holdings (`holdings_missing`): nothing is imported."""


@dataclass
class BookImport:
    run_id: int
    session: str  # the last closed session imported
    run: dict  # the ledger's `run` entry
    positions: list[dict]  # the ledger's `position` entries
    peaks: list[dict]  # `md_book_peak` entries: the book's start (the pot), then its peak
    end: dict | None  # an `md_book_end` entry when the book had ended
    later: list[str] = field(default_factory=list)  # sessions of position rows after `session` (not imported)
    peak_source: str = "pot"
    state_source: str = "close"  # "close": the close's own record; "fills": rebuilt from the fills (no record)
    not_known: list[str] = field(default_factory=list)  # "rule|symbol" whose earlier part sales are not known

    def notes(self) -> list[str]:
        """What did not come over, in words (the log and the preview)."""
        out = []
        if self.state_source == "fills":
            out.append("the last close has no record of part sales and past sales (an older release made it): they "
                       "are rebuilt from the booked fills. Shares from a spin-off are not marked as such: they are "
                       "not sold at the next closing auction by themselves")
        if self.not_known:
            out.append(f"not known whether a part was already sold: {', '.join(self.not_known)}. A stop or take "
                       "profit that sells a part counts as already done there, so no second part is sold; a stop is "
                       "measured from the last close, and the next one sells the rest. Check these holdings")
        return out

    def qty_by_symbol(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for p in self.positions:
            out[p["symbol"]] = out.get(p["symbol"], 0.0) + float(p["qty"])
        return out

    def summary(self) -> dict:
        return {"run_id": self.run_id, "session": self.session, "closes": len(self.run.get("closes") or ()),
                "cash": self.run["prior_cash"] - sum(float(p["qty"]) * float(p["px"]) for p in self.positions),
                "sleeves": {f"{p['strategy']}|{p['symbol']}": float(p["qty"]) for p in self.positions},
                "peak": self.peaks[-1]["peak"] if self.peaks else None, "peak_source": self.peak_source,
                "book_ended": self.end is not None, "later_sessions_not_imported": self.later,
                "sold_in_part": {f"{p['strategy']}|{p['symbol']}": p["parts"] for p in self.positions
                                 if p.get("parts")},
                "past_sales": len(self.run.get("sold") or ()), "state_source": self.state_source,
                "not_known": self.not_known, "notes": self.notes()}


def _close_ts(session: str) -> str:
    """16:00 New York on `session`: the time of an imported close (and the trade day of an imported position)."""
    return datetime.combine(date.fromisoformat(session[:10]), time(16), _NY).isoformat()


def _f(x) -> float:
    return float(x) if x is not None else 0.0


def close_state(b: Book, session: str) -> dict:
    """R2-ENGINE-2: what the ledger rows of a close do not hold and the owner's own exits and limits need.
    Of the multi-day rules only: the retired intraday rules have neither."""
    from kaibot.engine.failsafe import is_multi_day, multi_day_names

    names = multi_day_names()
    return {"session": session, "holdings": [
        {"strategy": s.strategy, "symbol": s.symbol, "realized": s.realized,
         **{k: v for k, v in (("parts", s.parts), ("origin", s.origin), ("moved", s.moved)) if v}}
        for s in b.sleeves.values() if is_multi_day(s.strategy, names)], "sales": [
            list(x) for x in b.sold if is_multi_day(x[0], names)]}


def _fills(events: Iterable[Mapping], rid: int) -> list[dict]:
    """The run's `multi_day_fill` events as the ledger's `fill` entries, in the order they were booked."""
    out = []
    for e in events:
        if e.get("type") == FILL_EVENT:
            p = dict(e.get("payload") or {})
            t = p.get("ts") or e.get("ts")
            t = t if isinstance(t, datetime) else datetime.fromisoformat(str(t)) if t else None
            out.append({**p, "run_id": rid, "session": str(t.astimezone(_NY).date()) if t else None})
    return out


def _with_state(rid: int, amount: float, pos: list[dict], last: str, events: Iterable[Mapping]) \
        -> tuple[list[dict], list[list], str, list[str]]:
    """(the positions with what they were sold in part for, the finished sales, where that comes from, the holdings
    it is not known of). See the module docstring."""
    events = list(events)
    fills, states = _fills(events, rid), [e["payload"] for e in events if e.get("type") == STATE_EVENT
                                          and (e.get("payload") or {}).get("session") == last]
    lost: list[str] = []
    if states:
        source, sales = "close", list(states[-1]["sales"])
        known = {(h["strategy"], h["symbol"]): h for h in states[-1]["holdings"]}
        ruled: Collection[str] = ()  # a holding the record lacks was bought after it: nothing to know
    else:
        source, lg = "fills", Ledger()
        lg.apply("run", {"run_id": rid, "amount": amount})
        for f in fills:
            if f["session"] is None or f["session"] <= last:
                lg.apply("fill", f)
        b = lg.books[rid]
        sales, qty = [list(x) for x in b.sold], {p["strategy"] + "|" + p["symbol"]: p["qty"] for p in pos}
        known = {k: {"parts": s.parts, "realized": s.realized} for k, s in b.sleeves.items()
                 if abs(s.qty - qty.get("|".join(k), 0.0)) <= QTY_TOL}  # else a split, a rename, a missed sale
        ruled = {f["strategy"] for f in fills if f.get("purpose") in PART_SALES}  # a rule that ever sold a part
    out = []
    for p in pos:
        key = (p["strategy"], p["symbol"])
        h = known.get(key)
        if h is None and p["strategy"] in ruled:
            lost.append("|".join(key))
            h = {"parts": {"stop": last, "profit": last}}
        got = {k: v for k, v in (h or {}).items() if k in ("parts", "origin", "moved", "realized") and v}
        for f in fills:  # sold in part after the record, or after the last close: the shares differ, the part is known
            if (f["strategy"], f["symbol"]) == key and f.get("purpose") in PART_SALES and f["session"] is not None \
                    and f["session"] >= max(last, p["session"]):
                got["parts"] = {**(got.get("parts") or {}), PART_SALES[f["purpose"]][0]: f["session"]}
        out.append({**p, **got})
    return out, sales, source, lost


def plan(run: Mapping, days: Iterable[Mapping], positions: Iterable[Mapping], halts: Iterable[Mapping] = (),
         book_line: Mapping | None = None, skip: Iterable[tuple[str, str]] = (),
         events: Iterable[Mapping] = ()) -> BookImport | None:
    """The ledger entries that rebuild run `run`'s book as of its last closed session, from its `ledger_day` rows
    (`days`), its `ledger_position` rows (`positions`, any sessions), its halt rows and the old engine's last
    `book_line` (heartbeat), and the run's `EVENTS` rows (`events`). None when Supabase has no closed session of the
    run (nothing to import: the run is attached as before). `skip`: (strategy, symbol) keys the engine already holds
    as intraday positions. Raises when the last close's holdings are not all there (`holdings_missing`)."""
    rid = int(run["id"])
    days = sorted((d for d in days if int(d["run_id"]) == rid), key=lambda d: str(d["session"]))
    if not days:
        return None
    events = list(events)
    rows = [r for r in positions if int(r["run_id"]) == rid]
    why = holdings_missing(days, rows, events)
    if why is not None:
        raise HoldingsMissing(why)
    amount = float(run["amount_usd"])
    last = str(days[-1]["session"])[:10]
    skip = set(skip)
    held = [r for r in rows if str(r["session"])[:10] == last and abs(_f(r.get("qty"))) > QTY_TOL
            and (r["strategy"], r["symbol"]) not in skip]
    later = sorted({str(r["session"])[:10] for r in rows if str(r["session"])[:10] > last})
    ts = _close_ts(last)
    pos = [{"run_id": rid, "strategy": r["strategy"], "symbol": r["symbol"], "qty": _f(r["qty"]),
            "px": _f(r["avg_cost"]), "mark": _f(r["mark"]), "session": str(r.get("opened_session") or last)[:10],
            "dividends": _f(r.get("dividends")), "ts": ts, "imported": True}
           for r in sorted(held, key=lambda r: (r["strategy"], r["symbol"]))]
    cost = sum(p["qty"] * p["px"] for p in pos)
    open_term = sum(p["qty"] * (p["mark"] - p["px"]) for p in pos)
    cash = _f(days[-1]["cash"])
    reported = [min(_f(d["pnl_venue"]), _f(d["pnl_shadow"])) for d in days]
    closes = [{k: d.get(k) for k in ("session", "start_equity", "close_equity", "close_equity_venue", "cash",
                                     "invested", "realized_venue", "pnl_venue", "pnl_shadow", "dividends")}
              | {"session": str(d["session"])[:10], "ts": _close_ts(str(d["session"])), "official": True}
              for d in days]
    closes[-1]["positions"] = [{"strategy": p["strategy"], "symbol": p["symbol"], "qty": p["qty"],
                                "avg_cost": p["px"], "mark": p["mark"], "priced": True, "opened": p["session"],
                                "dividends": p["dividends"]} for p in pos]
    pos, sales, state_source, not_known = _with_state(rid, amount, pos, last, events)
    close_equity = _f(days[-1]["close_equity"])
    body = {"run_id": rid, "amount": amount, "imported": True, "takeover": True, "prior_cash": cash + cost,
            "prior_days": reported, "closes": closes,
            # Book.equity at the marks is the imported close to the cent; the book's P&L is the venue's equity at
            # the close less the pot (all fills of a live run are the multi-day book's since M10 1.19)
            "carry": close_equity - (amount + sum(reported) + open_term),
            "book_carry": cash + cost - amount, "session": last, "sold": sales}
    peaks, source = _peaks(run, days, book_line, amount)
    end = None
    ended = [h for h in halts if int(h.get("run_id") or -1) == rid and h.get("kind") == "book_drawdown"]
    if ended or (book_line and _same_run(book_line, rid) and book_line.get("ended")):
        h = ended[-1] if ended else {}
        end = {"run_id": rid, "imported": True, "reason": h.get("reason") or "the old engine's heartbeat: ended",
               "session": h.get("session"), "ts": str(h.get("ts") or ts), "peak": peaks[-1]["peak"]}
    return BookImport(rid, last, body, pos, peaks, end, later, source, state_source, not_known)


def _same_run(book_line: Mapping, rid: int) -> bool:
    try:
        return int(book_line.get("run_id")) == rid
    except (TypeError, ValueError):
        return False


def _peaks(run: Mapping, days: list[Mapping], book_line: Mapping | None, amount: float) -> tuple[list[dict], str]:
    """The book's start (its first peak: the pot, at the run's first session) and its peak: the old engine's own
    (its heartbeat's `book_line.peak`, the journalled figure), else the highest venue equity of a close, never below
    the pot. That may be below the old peak (one seen within a session) or above it: the old engine did not count a
    close far above every price known before it until the next session showed it (R22-ENGINE-1), and the rows here do
    not say which close that was."""
    rid = int(run["id"])
    first = str(run.get("started_on") or days[0]["session"])[:10]
    start = {"run_id": rid, "peak": round(amount, 2), "ts": datetime.combine(date.fromisoformat(first), time(9, 30),
                                                                            _NY).isoformat(), "imported": True}
    peak, ts, source = amount, None, "pot"
    if book_line and _same_run(book_line, rid) and book_line.get("peak") is not None:
        peak, ts, source = max(amount, float(book_line["peak"])), book_line.get("peak_ts"), "heartbeat"
    else:
        best = max(days, key=lambda d: _f(d.get("close_equity_venue")))
        if _f(best.get("close_equity_venue")) > peak:
            peak, ts, source = _f(best["close_equity_venue"]), _close_ts(str(best["session"])), "closes"
    out = [start]
    if peak > amount + 0.005:
        out.append({"run_id": rid, "peak": round(peak, 2), "ts": ts or _close_ts(str(days[-1]["session"])),
                    "imported": True})
    return out, source


def differences(imp: BookImport, broker_positions: Mapping[str, Mapping], intraday: Mapping[str, float] = ()) \
        -> dict[str, dict[str, float]]:
    """Symbol -> {ledger, broker} for every symbol whose imported shares (plus the engine's intraday shares) are
    not the broker's."""
    mine = dict(imp.qty_by_symbol())
    for s, q in dict(intraday).items():
        mine[s] = mine.get(s, 0.0) + q
    theirs = {s: float(p.get("qty") or 0) for s, p in broker_positions.items()}
    return {s: {"ledger": mine.get(s, 0.0), "broker": theirs.get(s, 0.0)} for s in sorted(set(mine) | set(theirs))
            if abs(mine.get(s, 0.0) - theirs.get(s, 0.0)) > QTY_TOL}


def book_line_of(heartbeat_rows: Iterable[Mapping], journal_id: str | None = None) -> dict | None:
    """The `multi_day.book_line` of the engine's last heartbeat, unless that heartbeat is this journal's own."""
    for r in heartbeat_rows:
        d = r.get("detail") or {}
        if not isinstance(d, dict):
            continue
        j = d.get("journal") or {}
        if journal_id is not None and isinstance(j, dict) and j.get("id") == journal_id:
            continue
        bl = (d.get("multi_day") or {}).get("book_line") if isinstance(d.get("multi_day"), dict) else None
        if isinstance(bl, dict):
            return dict(bl)
    return None


def read_book(remote, rid) -> dict[str, list[dict]]:
    """The rows of run `rid` the import reads, for a new journal and the preview: every `ledger_day`, the
    `ledger_position` rows from the last closed session on (one row per holding and session: the whole run's soon
    pass one answer's limit), that close's state and the run's fills. Each read is complete or raises
    (`store.read_all`, R2-ENGINE-1), and so does a last close whose holdings are not all there (`holdings_missing`).
    No ledger rows before migration 0018 (the tables do not exist)."""
    from kaibot.engine.journal import _schema_missing

    q = {"run_id": f"eq.{rid}"}
    try:
        days = read_all(remote, "ledger_day", q, ("session",))
        since = {"session": f"gte.{days[-1]['session']}"} if days else {}
        pos = read_all(remote, "ledger_position", {**q, **since}, ("session", "strategy", "symbol"))
    except Exception as e:
        if not _schema_missing(e):
            raise
        days, pos = [], []
    events: list[dict] = []
    if days:
        events = read_all(remote, "event", {**q, "type": f"eq.{STATE_EVENT}", "ts": f"gte.{days[-1]['session']}"},
                          ("id",)) + read_all(remote, "event", {**q, "type": f"eq.{FILL_EVENT}"}, ("id",))
    why = holdings_missing(days, pos, events)
    if why is not None:
        raise HoldingsMissing(why)
    return {"ledger_day": days, "ledger_position": pos, "event": events}


def holdings_missing(days: Sequence[Mapping], positions: Iterable[Mapping], events: Iterable[Mapping] = ()) \
        -> str | None:
    """Audit loop 3: the last close reaches Supabase row by row, its `ledger_day` before its `ledger_position` rows. A
    takeover in between would import the cash without the holdings. Why the holdings of the last close are not all
    there (None: they are): fewer rows of that session than the close counted (`ledger_day.positions`), or a holding
    the close's own record names has none. A row with 0 shares is a row: what was sold, renamed or merged after the
    close keeps it, so a book that is all there is never refused."""
    if not days:
        return None
    last = str(days[-1]["session"])[:10]
    have = {(r["strategy"], r["symbol"]) for r in positions if str(r["session"])[:10] == last}
    named = [(e.get("payload") or {}).get("holdings") or [] for e in events if e.get("type") == STATE_EVENT
             and str((e.get("payload") or {}).get("session"))[:10] == last]
    lost = sorted({f"{h['strategy']}|{h['symbol']}" for h in named[-1] if (h["strategy"], h["symbol"]) not in have}) \
        if named else []
    count = max(int(days[-1].get("positions") or 0), len(named[-1]) if named else 0)
    if len(have) >= count and not lost:
        return None
    shown = ", ".join(lost[:5]) + (f" and {len(lost) - 5} more" if len(lost) > 5 else "")
    return (f"the close of {last} has {count} holdings and Supabase has the rows of only {len(have)}: the old engine "
            "has not sent them all yet. Nothing is taken over. Start the old computer's engine again until its journal "
            "shows pending 0, stop it, then start here again" + (f". Missing: {shown}" if lost else ""))


def preview(remote, broker) -> dict:
    """What a fresh journal would import now, and whether it matches the broker: read-only (`--check`'s `takeover`
    line, and `python -m kaibot.engine.takeover`). Reads Supabase and the broker; writes nothing."""
    run = remote.active_run()
    if not run:
        return {"active_run": None, "import": "nothing to import"}
    got = read_book(remote, run["id"])
    imp = plan(run, got["ledger_day"], got["ledger_position"],
               read_all(remote, "halt", {"run_id": f"eq.{run['id']}"}, ("id",)),
               book_line_of(remote.select("heartbeat", {"process": "eq.engine"})), events=got["event"])
    if imp is None:
        return {"active_run": run["id"], "import": "no closed session in Supabase: the run is attached as before"}
    diff = differences(imp, broker.positions())
    return {**imp.summary(), "matches_broker": not diff, "differences": diff,
            "verdict": "ok: buys may resume after the start-up check" if not diff else
            "differences: buys stay blocked until they are resolved or accepted (docs/ops/ledger.md 'Taking over')"}


def main(argv=None) -> None:  # pragma: no cover - wiring only (the engine's settings, Supabase and Alpaca paper)
    ap = argparse.ArgumentParser(description="What a takeover with a fresh journal imports (read-only).")
    ap.parse_args(argv)
    from kaibot.engine.__main__ import build
    from kaibot.engine.config import Settings

    eng = build(Settings.from_env())
    out = preview(getattr(eng.store, "remote", None) or eng.store, eng.broker)
    print(json.dumps(out, indent=1, default=str))
    raise SystemExit(0 if out.get("matches_broker", True) else 1)


if __name__ == "__main__":  # pragma: no cover
    main()
