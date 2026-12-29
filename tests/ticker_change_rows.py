"""Rows for the ticker-change tests (migration 0132): the real engine on SimBroker over three sessions (the DST world), with the
venue renaming a held stock or paying for it in another company's shares before an open. Only the clock of the events is set to the
world's, as on a Mac that lives that day; nothing in a row is made by hand."""

# ruff: noqa: E501
from __future__ import annotations

import functools
import json
import sys
from datetime import datetime
from pathlib import Path

DST = str(Path(__file__).resolve().parent / "dst")
TABLES = ("run", "ledger_day", "ledger_position", "daily_result", "event")
NEVER = "2026-08-06"  # past the last session: the venue's corporate actions of every session happen


@functools.cache
def engine_rows(plan: tuple, *forced: tuple, rules: int = 1) -> dict[str, list[dict]]:
    """`plan`: for D1 (Mon 3 Aug), D2 and D3 what the rule wants to hold (None: no decision that day). `forced`: the venue's actions,
    (fault, "<symbol>|<session>", param). `rules`: how many rules trade the plan (1 or 2)."""
    if DST not in sys.path:
        sys.path.insert(0, DST)
    from scenarios import quiet_in
    from world import SUMMER, World

    from kaibot.broker.faulty import Forced
    from kaibot.engine import journal

    w = World(quiet_in(SUMMER, dict(zip(SUMMER.sessions, plan, strict=True)), forced=tuple(Forced(*f) for f in forced), heal=NEVER, rules=rules))

    class WorldTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return w.clock()

    was, journal.datetime = journal.datetime, WorldTime
    try:
        r = w.run()
    finally:
        journal.datetime = was
    assert r.ok, r.report()
    return {t: json.loads(json.dumps(w.replica.tables.get(t, []), default=str)) for t in TABLES}


def rows_sql(rows: dict[str, list[dict]]) -> str:
    """The rows as inserts (numbers and names as the engine wrote them; the event chain's hash is not checked here)."""
    out = ["set local session_replication_role = replica;"]
    for t in TABLES:
        data = [{**r, **({"hash": "x"} if t == "event" else {})} for r in rows[t]]
        if t == "event":  # another test of this worker may have left an event under one of these ids; the caller's transaction is rolled back
            out.append(f"delete from kaibot.event where id in ({', '.join(str(r['id']) for r in data) or 'null'});")
        cols = ", ".join(sorted({c for r in data for c in r} - {"jseq"}))
        body = json.dumps(data).replace("'", "''")
        out.append(f"insert into kaibot.{t} ({cols}) overriding system value select {cols} from jsonb_populate_recordset(null::kaibot.{t}, '{body}'::jsonb);")
    return "\n".join([*out, "set local session_replication_role = origin;"]) + "\n"
