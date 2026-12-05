"""Which booked closes are provisional, and what would the official closes change? A read-only preview.

    python scripts/preview_official_closes.py --env ~/Projects/kaibot-secrets/.env
    python scripts/preview_official_closes.py --journal data/live/journal.sqlite --closes closes.csv

Third audit, findings W-1 and W-5. Until the fix the engine booked, as a session's close, the last minute bar it
held when the market closed. With the fix the engine marks every such session again from its SIP daily bars, at its
first tick with the market closed (engine/official_close.py, `Bookkeeping._official_closes`): the SPY return of
`daily_result`, the marks of `ledger_position`, the equity figures of `ledger_day`. This script prints, before that
happens (or after it: then it says nothing is left), exactly what that pass would book: per session the SPY return
booked and the official one, each holding's mark and its official close, and by how much the pot's close moves; then
"SPY, same start" and the pot as the dashboard computes them, before and after.

It is not a second implementation: the sessions come from `official_close.provisional`, each entry from
`official_close.entry` and the ledger from the journal's own fold, which are the engine's code.

Safe to run while the engine is stopped or running:

- the journal is opened read-only (as scripts/preview_next_send.py opens it); no entry is ever written;
- no broker and no Supabase;
- the official closes are read from Alpaca's market data with the keys of the env file (`GET /v2/stocks/bars`,
  1Day, feed sip, adjustment raw: the daily store's source; the fund's dividends from `/v1/corporate-actions`), or,
  with `--closes`, from a CSV file with the header `symbol,session,close` and no network at all (then without
  dividends: an ex-date of the fund in the window is not counted).
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections.abc import Mapping
from datetime import UTC, date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))  # run from a checkout without installing
sys.path.insert(0, str(Path(__file__).resolve().parent))

from preview_next_send import ReadOnlyJournal  # noqa: E402

from kaibot.common import switches  # noqa: E402
from kaibot.engine import official_close as oc  # noqa: E402
from kaibot.engine.config import ROOT, load_env_file  # noqa: E402
from kaibot.engine.journal import JournalStore, journal_path  # noqa: E402
from kaibot.engine.ledger import LEDGER_KINDS, Ledger  # noqa: E402


def closes_from_csv(path: str | Path) -> oc.Closes:
    """`official_close.Closes` from a file `symbol,session,close` (what an offline review reads)."""
    table: dict[str, dict[date, float]] = {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            table.setdefault(r["symbol"].strip().upper(), {})[date.fromisoformat(r["session"].strip())] = float(
                r["close"])

    def read(symbols, first: date, last: date, now: datetime) -> dict[str, dict[date, float]]:
        return {s: {d: c for d, c in table.get(s, {}).items() if d <= last} for s in symbols if s in table}

    return read


def preview(journal_file: str | Path, closes: oc.Closes, *, spy: str = "SPY", now: datetime | None = None) -> dict:
    """What the engine's next pass would book, as a dict (`render` writes it in plain words)."""
    now = now or datetime.now(UTC)
    journal = ReadOnlyJournal(journal_file)
    try:
        store = JournalStore(journal)  # the journal's own tables, read only: no Supabase behind it
        run = store.active_run()
        ledger = Ledger.fold(journal.entries(kinds=LEDGER_KINDS))
        rid = int(run["id"]) if run else (sorted(ledger.books)[-1] if ledger.books else None)
        out: dict = {"journal": journal.path, "journal_mode": journal.mode, "last_entry": journal.last,
                     "now": now.isoformat(), "run_id": rid, "sessions": [], "waiting": [], "second_read": []}
        if rid is None:
            out["note"] = "the journal has no paper run"
            return out
        b = ledger.book(rid)
        rows = {str(r["session"]): r for r in store.select("daily_result", {"run_id": f"eq.{rid}"})}
        entries = {str(e.get("session")): e for *_, e in journal.entries(kinds=("official_close",))
                   if e.get("run_id") == rid}
        amount = float((run or {}).get("amount_usd") or (b.amount if b is not None else 0.0))
        out.update(amount=amount, booked=sorted(entries),
                   second_read=sorted(s for s, e in entries.items() if not e.get("final")))
        pending = oc.provisional(rows, (c.session for c in b.closes) if b is not None else (), entries)
        today = now.astimezone(oc.ET).date()
        out["waiting"] = [s for s in pending if date.fromisoformat(s) >= today]  # the engine asks its calendar
        pending = [s for s in pending if s not in out["waiting"]]
        # #879: each return from the run's previous booked close; an entry measured across a session the run did
        # not book (booked before the fix) is read again (Bookkeeping._official_off_base)
        since = oc.booked_before({*rows, *((c.session for c in b.closes) if b is not None else ())})
        out["rebase"] = sorted(s for s, e in entries.items() if since.get(s) is not None
                               and (e.get("spy") or {}).get("prev_session") not in (None, since[s]))
        pending = sorted({*pending, *out["rebase"]})
        before_rets = {s: (float(r["spy_ret"]) if r.get("spy_ret") is not None else None) for s, r in rows.items()}
        after_rets = dict(before_rets)
        pot_before = pot_after = float(b.closes[-1].close_equity) if b is not None and b.closes else amount
        if pending:
            by_session = {c.session: c for c in b.closes} if b is not None else {}
            symbols = sorted({spy} | {p["symbol"] for s in pending if s in by_session
                                      for p in by_session[s].positions})
            bases = [since[s] for s in pending if since.get(s) is not None]
            first, last = date.fromisoformat(min([pending[0], *bases])), date.fromisoformat(pending[-1])
            got = closes(symbols, first, last, now)
            dividends = getattr(closes, "dividends", None)  # the fund's, by ex-date (none with --closes)
            paid = dividends(spy, first, last) if dividends is not None else {}
            for s in pending:
                day = date.fromisoformat(s)
                base = date.fromisoformat(since[s]) if since.get(s) is not None else None
                fund = got.get(spy) or {}
                at = oc.base_of(fund, day, base)
                part = oc.spy_part(spy, fund, day, oc.dividends_between(paid, at, day) if at else 0.0, base)
                if part is None:
                    out["sessions"].append({"session": s, "note": f"no daily bar of {spy} for this session (or for "
                                                                  "the one before it): it would stay provisional"})
                    continue
                c = by_session.get(s)
                body, _ = oc.entry(rid, s, part, c.positions if c is not None else [], got, before_rets.get(s), now,
                                   entries.get(s) if s in out["rebase"] else None)
                out["sessions"].append(json.loads(json.dumps(body, default=str)))
                if s in after_rets:
                    after_rets[s] = part["ret"]
                if c is not None and b.closes[-1].session == s:
                    pot_after += body["moved"]
        order = sorted(rows)
        out["same_start"] = {"before": oc.same_start(amount, [before_rets[s] for s in order]),
                             "after": oc.same_start(amount, [after_rets[s] for s in order])}
        out["pot"] = {"session": b.closes[-1].session if b is not None and b.closes else None,
                      "before": pot_before, "after": pot_after}
        return out
    finally:
        journal.close()


def _pct(x) -> str:
    return "none" if x is None else f"{float(x) * 100:+.4f}%"


def render(p: Mapping) -> str:
    ro = ("read-only, next to a write-ahead log: an engine has it open" if p["journal_mode"] == "ro"
          else "read-only; no engine has it open")
    lines = ["Preview of the official closes. Nothing is written.",
             f"Journal: {p['journal']} ({ro}; entries up to number {p['last_entry']}). Now: {p['now']}."]
    if p.get("run_id") is None:
        return "\n".join([*lines, p.get("note", "")])
    lines.append(f"Run {p['run_id']}, started with ${p['amount']:,.2f}. Sessions already at their official close: "
                 f"{len(p['booked'])}.")
    if p["second_read"]:
        lines.append("Booked from the evening's read, to be read once more from the complete bar: "
                     + ", ".join(p["second_read"]) + ".")
    if p.get("rebase"):
        lines.append("Measured from a session the run did not book, read again from the previous booked close (#879): "
                     + ", ".join(p["rebase"]) + ".")
    if p["waiting"]:
        lines.append("Closed today, not previewed (the engine reads the bar 30 minutes after the close): "
                     + ", ".join(p["waiting"]) + ".")
    if not p["sessions"]:
        lines.append("No earlier session is provisional: the engine's next pass books nothing.")
    for e in p["sessions"]:
        lines.append("")
        if "note" in e:
            lines.append(f"{e['session']}: {e['note']}")
            continue
        spy = e["spy"]
        diff = "" if spy["was"] is None else f" ({(spy['ret'] - spy['was']) * 100:+.3f} points)"
        div = f" plus the dividend of {spy['dividend']}" if spy.get("dividend") else ""
        lines.append(f"{e['session']}: {spy['symbol']} {_pct(spy['was'])} booked -> {_pct(spy['ret'])} official{diff}"
                     f"; close {spy['close']}{div} over {spy['prev_close']} of {spy['prev_session']}.")
        for k, px in sorted(e["prices"].items()):
            lines.append(f"  {k.partition('|')[2]:<7} mark {e['was'][k]:.4f} -> {px:.4f}")
        if e.get("unpriced"):
            lines.append("  no daily bar, the mark stays: " + ", ".join(e["unpriced"]))
        if e["prices"]:
            lines.append(f"  the close's equity moves by ${e['moved']:+,.2f}")
    s, pot = p["same_start"], p["pot"]
    lines.append("")
    lines.append(f"\"SPY, same start\" (the rows compounded, as the dashboard does): ${s['before']:,.2f} "
                 f"({(s['before'] / p['amount'] - 1) * 100:+.2f}%) -> ${s['after']:,.2f} "
                 f"({(s['after'] / p['amount'] - 1) * 100:+.2f}%).")
    if pot["session"]:
        lines.append(f"The pot at the close of {pot['session']}: ${pot['before']:,.2f} -> ${pot['after']:,.2f}. "
                     f"Pot less \"same start\": ${pot['before'] - s['before']:,.2f} -> "
                     f"${pot['after'] - s['after']:,.2f}.")
    lines.append("")
    lines.append("The engine books this itself at its first tick with the market closed, one `official_close` journal "
                 "entry and event per session. The old figures stay in each entry and event (`was`).")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="scripts/preview_official_closes.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--env", help="the engine's .env file: KAIBOT_DATA_DIR, and Alpaca's keys for the daily bars")
    ap.add_argument("--journal", help="the journal file (default: <KAIBOT_DATA_DIR>/journal.sqlite)")
    ap.add_argument("--closes", help="a CSV file symbol,session,close with the official closes: no network is used")
    ap.add_argument("--spy", default="SPY", help="the market fund (config/universe_seed.yaml `market`)")
    ap.add_argument("--now", help="pretend it is this time (ISO, with offset); default: now")
    ap.add_argument("--json", action="store_true", help="print the preview as JSON")
    a = ap.parse_args(argv)
    load_env_file(a.env or switches.text("KAIBOT_ENV_FILE"))
    jfile = Path(a.journal) if a.journal else journal_path(switches.get("KAIBOT_DATA_DIR") or ROOT / "data" / "live")
    now = datetime.fromisoformat(a.now) if a.now else None
    if now is not None and now.tzinfo is None:
        ap.error("--now needs an offset, e.g. 2026-11-28T10:00:00-05:00")
    if a.closes:
        closes = closes_from_csv(a.closes)
    else:
        key = os.environ.get("ALPACA_API_KEY")
        secret = os.environ.get("ALPACA_SECRET") or os.environ.get("ALPACA_API_SECRET")
        if not key or not secret:
            print("no Alpaca keys in the environment: pass --env <the engine's .env>, or --closes <file>",
                  file=sys.stderr)
            return 2
        from kaibot.engine.alpaca import AlpacaData

        closes = oc.DailyCloses(AlpacaData(key, secret))
    try:
        p = preview(jfile, closes, spy=a.spy, now=now)
    except FileNotFoundError as e:
        print(str(e), file=sys.stderr)
        return 2
    print(json.dumps(p, indent=1, default=str) if a.json else render(p))
    return 0


if __name__ == "__main__":
    sys.exit(main())
