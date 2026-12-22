"""The event log's hash chains, checked (audit 6, E36-8, #1592; migration 0097).

`kaibot.event` is append-only (a trigger refuses UPDATE and DELETE) and every row carries `prev_hash` and `hash`.
Before 0097 several processes wrote one chain, each from its own cached tip, so it forked; nothing checked it.
Now each writer keeps its own chain:

- the engine (journal/JournalStore.event): `writer` null, hash = sha256("<prev>|<ts>|<type>|<payload>");
- every other process (engine/store.Store.event): `writer` = its name ("watchdog", a script "<name>:<pid>"),
  hash = sha256("<writer>|<prev>|<ts>|<type>|<payload>"), chained on that writer's newest row.

`verify(rows)` checks each writer's rows in id order: every row's hash is recomputed (`why: "hash"`: the row was
changed), and every row after the first of its writer in the window must name the previous row's hash
(`why: "link"`: a row was removed, or two processes wrote one chain). The first row of a writer in the window is
the anchor. Rows written before 0097 by a process other than the engine carry no writer either: a window that
reaches back before 0097 reports their forks too.

`python -m kaibot.engine.event_chain [--days N]` reads the last N days (default 2) with the engine's service key,
prints one line per writer and exits 1 on a break. Read only."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime, timedelta

PAGE = 1000


def iso(ts) -> str:
    """The `ts` the writer hashed: Python's isoformat of the UTC time (Postgres drops trailing zeros)."""
    t = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    return t.astimezone(UTC).isoformat()


def row_hash(row: dict) -> str:
    who = f"{row['writer']}|" if row.get("writer") else ""
    body = json.dumps(row["payload"], sort_keys=True)
    text = f"{who}{row.get('prev_hash') or ''}|{iso(row['ts'])}|{row['type']}|{body}"
    return hashlib.sha256(text.encode()).hexdigest()


def verify(rows: Iterable[dict]) -> list[dict]:
    """Every break in each writer's chain: [{"id", "writer", "why": "hash" | "link"}], in id order. Pure."""
    last: dict[str | None, dict] = {}
    out = []
    for r in sorted(rows, key=lambda r: int(r["id"])):
        w = r.get("writer") or None
        try:
            ok = row_hash(r) == r.get("hash")
        except (KeyError, TypeError, ValueError):
            ok = False
        if not ok:
            out.append({"id": r["id"], "writer": w, "why": "hash"})
        prev = last.get(w)
        if prev is not None and r.get("prev_hash") != prev.get("hash"):
            out.append({"id": r["id"], "writer": w, "why": "link"})
        last[w] = r
    return out


def read_rows(days: float) -> list[dict]:
    """The events of the last `days` days from Supabase (the engine's .env), in id order, page by page."""
    from kaibot.engine.config import Settings
    from kaibot.engine.store import Store

    s = Settings.from_env(strict_switches=False, need_fred=False)
    store = Store(s.supabase_url, s.supabase_service_key)
    since = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    rows: list[dict] = []
    after = 0
    while True:
        page = store.select("event", {"select": "id,ts,type,payload,prev_hash,hash,writer", "ts": f"gte.{since}",
                                      "id": f"gt.{after}", "order": "id.asc", "limit": str(PAGE)})
        rows += page
        if len(page) < PAGE:
            return rows
        after = int(page[-1]["id"])


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="check the event log's hash chains (E36-8)")
    ap.add_argument("--days", type=float, default=2.0, help="how many days back to read (default 2)")
    a = ap.parse_args(argv)
    rows = read_rows(a.days)
    breaks = verify(rows)
    writers: dict[str, int] = {}
    for r in rows:
        k = r.get("writer") or "engine"
        writers[k] = writers.get(k, 0) + 1
    bad: dict[str, list[dict]] = {}
    for b in breaks:
        bad.setdefault(b["writer"] or "engine", []).append(b)
    for w, n in sorted(writers.items()):
        got = bad.get(w, [])
        print(f"{w}: {n} rows, " + ("whole" if not got else
              f"{len(got)} break(s): " + ", ".join(f"id {b['id']} ({b['why']})" for b in got[:10])))
    print("ALL CHAINS WHOLE" if not breaks else f"{len(breaks)} break(s) in the event log")
    return 1 if breaks else 0


if __name__ == "__main__":
    raise SystemExit(main())
