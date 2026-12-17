"""Audit 6, E36-8 (#1592): the "hash-chained" event log was never verified and had more than one writer.

The engine chains `kaibot.event` rows in its journal; the watchdog and every script that uses `Store.event` loaded
the newest hash once and then chained from their own cached value, so the chain forked as soon as two processes
wrote. No code outside the tests ever checked `prev_hash`.

Now (migration 0097: column `kaibot.event.writer`): every writer other than the engine names itself (`writer`,
the watchdog "watchdog", a script `<name>:<pid>`) and chains on ITS OWN newest row; the engine's rows keep
`writer` null (the engine is one process at a time, behind the lease) and its chain goes on from the newest engine
row. `engine/event_chain.verify` checks each writer's chain (links and hashes); `python -m kaibot.engine.event_chain`
reads the last days from Supabase and exits 1 on a break. Before 0097 is applied a Store writes as before."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

import pytest

from kaibot.engine import event_chain
from kaibot.engine.store import Store, StoreError


class Db:
    """`kaibot.event` behind PostgREST, enough for Store: insert, and select with eq./is.null filters."""

    def __init__(self, has_writer: bool = True):
        self.rows: list[dict] = []
        self.has_writer = has_writer

    def call(self, method, path, params=None, body=None, **kw):
        assert path == "event"
        params = dict(params or {})
        if method == "POST":
            if "writer" in body and not self.has_writer:
                raise StoreError("POST event -> 400: column writer does not exist")
            self.rows.append({"id": len(self.rows) + 1, "writer": None, **json.loads(json.dumps(body, default=str))})
            return None
        rows = list(self.rows)
        w = params.pop("writer", None)
        if w is not None:
            if not self.has_writer:
                raise StoreError("GET event -> 400: column event.writer does not exist")
            rows = [r for r in rows if (r.get("writer") is None if w == "is.null" else r.get("writer") == w[3:])]
        if params.get("order") == "id.desc":
            rows = rows[::-1]
        return rows[: int(params.get("limit", len(rows)))]


def store(db: Db, writer: str | None = None) -> Store:
    s = Store("https://example.supabase.co", "k", writer=writer)
    s._call = db.call  # type: ignore[method-assign]
    return s


def engine_event(db: Db, prev: str | None, kind: str, payload: dict) -> str:
    """The engine's write (engine/journal.JournalStore.event): writer null, chained on its own rows."""
    ts = datetime.now(UTC)
    h = hashlib.sha256(f"{prev or ''}|{ts.isoformat()}|{kind}|{json.dumps(payload, sort_keys=True)}".encode()
                       ).hexdigest()
    db.rows.append({"id": len(db.rows) + 1, "ts": ts.isoformat(), "run_id": None, "type": kind, "payload": payload,
                    "prev_hash": prev, "hash": h, "writer": None})
    return h


def test_e36_8_two_writers_and_the_engine_each_keep_a_whole_chain():
    db = Db()
    wd, sc = store(db, "watchdog"), store(db, "script:1")
    h = engine_event(db, None, "engine_start", {"a": 1})
    wd.event("watchdog_recovered", {"x": 1})
    h = engine_event(db, h, "tick", {"a": 2.5})
    sc.event("watchdog_recovered", {"y": [1, 2]})
    wd.event("watchdog_recovered", {"x": 2})
    engine_event(db, h, "tick", {"a": 3})
    sc.event("watchdog_recovered", {"y": "z"})
    assert event_chain.verify(db.rows) == []
    assert {r["writer"] for r in db.rows} == {None, "watchdog", "script:1"}
    wd_rows = [r for r in db.rows if r["writer"] == "watchdog"]
    assert wd_rows[1]["prev_hash"] == wd_rows[0]["hash"]  # its own newest, not the engine's


def test_e36_8_a_new_process_of_a_writer_chains_on_that_writers_newest_row():
    db = Db()
    store(db, "watchdog").event("watchdog_recovered", {})
    engine_event(db, None, "engine_start", {})
    store(db, "watchdog").event("watchdog_recovered", {})  # a restarted watchdog
    assert event_chain.verify(db.rows) == []


def test_e36_8_before_the_fix_one_shared_chain_forked():
    """What the audit saw: two writers with no writer column, each chaining on its cached hash."""
    db = Db(has_writer=False)
    a, b = store(db, "watchdog"), store(db, "script:1")
    a.event("watchdog_recovered", {})
    b.event("watchdog_recovered", {})  # loads a1 as its prev
    a.event("watchdog_recovered", {})  # chains on a1 again: a fork
    assert all("writer" not in r or r["writer"] is None for r in db.rows)  # written as before 0097
    assert event_chain.verify(db.rows)  # the fork is found (all three are the null writer's chain)


def test_e36_8_a_deleted_row_is_found():
    db = Db()
    wd = store(db, "watchdog")
    for i in range(4):
        wd.event("watchdog_recovered", {"i": i})
    del db.rows[1]
    (b,) = event_chain.verify(db.rows)
    assert b["writer"] == "watchdog" and b["why"] == "link"


def test_e36_8_a_changed_payload_is_found():
    db = Db()
    wd = store(db, "watchdog")
    for i in range(3):
        wd.event("watchdog_recovered", {"i": i})
    db.rows[1]["payload"] = {"i": 99}
    assert [b["why"] for b in event_chain.verify(db.rows)] == ["hash"]


def test_e36_8_a_changed_engine_row_is_found():
    db = Db()
    h = engine_event(db, None, "engine_start", {"a": 1})
    engine_event(db, h, "tick", {"a": 2})
    db.rows[0]["type"] = "other"
    assert [b["why"] for b in event_chain.verify(db.rows)] == ["hash"]


def test_e36_8_without_migration_0097_a_store_writes_as_before():
    db = Db(has_writer=False)
    wd = store(db, "watchdog")
    wd.event("watchdog_recovered", {})
    wd.event("watchdog_recovered", {})
    assert len(db.rows) == 2 and db.rows[1]["prev_hash"] == db.rows[0]["hash"]


def test_e36_8_the_default_writer_names_the_process():
    s = Store("https://example.supabase.co", "k")
    assert s.writer and ":" in s.writer


def test_e36_8_the_watchdog_names_itself():
    import inspect

    from kaibot.engine import watchdog

    assert 'writer="watchdog"' in inspect.getsource(watchdog.main)


def test_e36_8_the_engine_takes_up_its_chain_from_its_own_newest_row():
    from kaibot.engine.journal import engine_chain_tip

    db = Db()
    h = engine_event(db, None, "engine_start", {})
    store(db, "watchdog").event("watchdog_recovered", {})
    assert engine_chain_tip(store(db)) == h
    assert engine_chain_tip(store(Db(has_writer=False))) is None  # an empty table, before 0097: as before


def test_e36_8_the_command_exits_1_on_a_break(monkeypatch, capsys):
    db = Db()
    wd = store(db, "watchdog")
    for i in range(3):
        wd.event("watchdog_recovered", {"i": i})
    monkeypatch.setattr(event_chain, "read_rows", lambda days: db.rows)
    assert event_chain.main(["--days", "2"]) == 0
    del db.rows[1]
    assert event_chain.main(["--days", "2"]) == 1
    assert "watchdog" in capsys.readouterr().out


@pytest.mark.parametrize("ts", ["2026-12-17T20:51:00.123450+00:00", "2026-12-17T20:51:00+00:00"])
def test_e36_8_a_time_read_back_from_postgres_hashes_the_same(ts):
    t = datetime.fromisoformat(ts)
    assert event_chain.iso(t.isoformat().replace(".123450", ".12345")) == t.isoformat()
