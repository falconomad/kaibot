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
- the engine's last heartbeat: `multi_day.book_line` (the book's journalled peak and its time).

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
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from kaibot.engine.store import read_all

_NY = ZoneInfo("America/New_York")
QTY_TOL = 1e-6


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
                "book_ended": self.end is not None, "later_sessions_not_imported": self.later}


def _close_ts(session: str) -> str:
    """16:00 New York on `session`: the time of an imported close (and the trade day of an imported position)."""
    return datetime.combine(date.fromisoformat(session[:10]), time(16), _NY).isoformat()


def _f(x) -> float:
    return float(x) if x is not None else 0.0


def plan(run: Mapping, days: Iterable[Mapping], positions: Iterable[Mapping], halts: Iterable[Mapping] = (),
         book_line: Mapping | None = None, skip: Iterable[tuple[str, str]] = ()) -> BookImport | None:
    """The ledger entries that rebuild run `run`'s book as of its last closed session, from its `ledger_day` rows
    (`days`), its `ledger_position` rows (`positions`, any sessions), its halt rows and the old engine's last
    `book_line` (heartbeat). None when Supabase has no closed session of the run (nothing to import: the run is
    attached as before). `skip`: (strategy, symbol) keys the engine already holds as intraday positions."""
    rid = int(run["id"])
    days = sorted((d for d in days if int(d["run_id"]) == rid), key=lambda d: str(d["session"]))
    if not days:
        return None
    amount = float(run["amount_usd"])
    last = str(days[-1]["session"])[:10]
    skip = set(skip)
    rows = [r for r in positions if int(r["run_id"]) == rid]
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
    close_equity = _f(days[-1]["close_equity"])
    body = {"run_id": rid, "amount": amount, "imported": True, "takeover": True, "prior_cash": cash + cost,
            "prior_days": reported, "closes": closes,
            # Book.equity at the marks is the imported close to the cent; the book's P&L is the venue's equity at
            # the close less the pot (all fills of a live run are the multi-day book's since M10 1.19)
            "carry": close_equity - (amount + sum(reported) + open_term),
            "book_carry": cash + cost - amount, "session": last}
    peaks, source = _peaks(run, days, book_line, amount)
    end = None
    ended = [h for h in halts if int(h.get("run_id") or -1) == rid and h.get("kind") == "book_drawdown"]
    if ended or (book_line and _same_run(book_line, rid) and book_line.get("ended")):
        h = ended[-1] if ended else {}
        end = {"run_id": rid, "imported": True, "reason": h.get("reason") or "the old engine's heartbeat: ended",
               "session": h.get("session"), "ts": str(h.get("ts") or ts), "peak": peaks[-1]["peak"]}
    return BookImport(rid, last, body, pos, peaks, end, later, source)


def _same_run(book_line: Mapping, rid: int) -> bool:
    try:
        return int(book_line.get("run_id")) == rid
    except (TypeError, ValueError):
        return False


def _peaks(run: Mapping, days: list[Mapping], book_line: Mapping | None, amount: float) -> tuple[list[dict], str]:
    """The book's start (its first peak: the pot, at the run's first session) and its peak: the old engine's own
    (its heartbeat's `book_line.peak`, the journalled figure), else the highest venue equity of a close (each close
    the old engine booked raised its peak to at least that) and never below the pot."""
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
    """The rows of run `rid` the import reads, for a new journal and the preview: every `ledger_day`, and the
    `ledger_position` rows from the last closed session on (one row per holding and session: the whole run's soon
    pass one answer's limit). Each read is complete or raises (`store.read_all`, R2-ENGINE-1). No ledger rows before
    migration 0018 (the tables do not exist)."""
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
    return {"ledger_day": days, "ledger_position": pos}


def preview(remote, broker) -> dict:
    """What a fresh journal would import now, and whether it matches the broker: read-only (`--check`'s `takeover`
    line, and `python -m kaibot.engine.takeover`). Reads Supabase and the broker; writes nothing."""
    run = remote.active_run()
    if not run:
        return {"active_run": None, "import": "nothing to import"}
    got = read_book(remote, run["id"])
    imp = plan(run, got["ledger_day"], got["ledger_position"],
               read_all(remote, "halt", {"run_id": f"eq.{run['id']}"}, ("id",)),
               book_line_of(remote.select("heartbeat", {"process": "eq.engine"})))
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
