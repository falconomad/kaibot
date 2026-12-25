"""#546 (weekly mutation testing), sixth pass on `engine/journal.py` (8 Dec 2026): the store on top of the journal.

Written for the survivors of the branch trial of 8 Dec 2026 (journal: 482 of 2,956):

- the fold (`_apply`): ids of rows not kept in memory, the event chain's last hash, the applied commands;
- the start (`__init__`, `_load_snapshot`): the defaults, a snapshot start against a full fold, `import` and
  `adopt` entries, a read-only journal (no `stream`, a `last` that is a number: scripts/preview_next_send.py);
- the reads and writes (`_from_journal`, `insert`, `upsert`, `mark_applied`, `_ours`);
- `event`: its hash, its row and the warning after an unregistered name;
- `observe`, `verify_identity` and the parts of `bootstrap` outside the event chain (#1112 is being fixed in
  parallel: nothing here reads the chain a bootstrap leaves).
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from datetime import UTC, datetime

import pytest

from kaibot.engine import event_names
from kaibot.engine import journal as J
from kaibot.engine.journal import (
    ID_SPAN,
    ID_TABLES,
    JSEQ_TABLES,
    BootstrapError,
    IdentityError,
    IdentityUnreadable,
    Journal,
    JournalStore,
    SnapshotMismatch,
    live_store,
    state_digest,
)
from kaibot.engine.store import StoreError


def ins(table, row):
    return {"op": "insert", "table": table, "row": row}


def store_of(entries, **kw):
    j = Journal(":memory:")
    for kind, body in entries:
        j.append(kind, body)
    return j, JournalStore(j, None, **kw)


class ReadOnly:
    """A read-only journal as scripts/preview_next_send.py has it: `entries` alone, `last` a number."""

    def __init__(self, j: Journal):
        self.j, self.last, self.id_base = j, j.last_seq(), j.id_base

    def entries(self, after=0, kinds=None, limit=None):
        return self.j.entries(after=after, kinds=kinds, limit=limit)

    def last_seq(self):
        return self.last


# ---------------------------------------------------------------- the fold (_apply)


def test_a_row_not_kept_in_memory_still_moves_the_id_counter():
    _, s = store_of([("row", ins("ledger", {"id": 50, "ts": "t1"})),
                     ("row", {"op": "update", "table": "ledger", "match": {"ts": "t1"}, "values": {"cash": 1}}),
                     ("row", ins("ledger", {"id": "x", "ts": "t2"}))],  # not a number: never an id of ours
                    keep=lambda t: t != "ledger")
    assert s.state()["max_id"] == 50 and "ledger" not in s.tables
    assert s.insert("halt", {"kind": "k"})["id"] == 51


def test_a_kept_row_with_an_id_that_is_not_a_number_is_folded_without_counting():
    _, s = store_of([("row", ins("halt", {"id": "abc", "kind": "k"}))])
    assert s.tables["halt"] == [{"id": "abc", "kind": "k"}] and s.state()["max_id"] == 0


def test_only_an_event_row_moves_the_chain_hash():
    _, s = store_of([("row", ins("event", {"id": 1, "type": "x", "hash": "h1"})),
                     ("row", ins("fill", {"id": 2, "hash": "zz"}))])
    assert s.state()["prev_hash"] == "h1"


def test_only_a_command_update_with_applied_at_marks_it_applied():
    _, s = store_of([("row", ins("command", {"id": 7, "kind": "pause"})),
                     ("row", ins("command", {"id": 8, "applied_at": "t"})),
                     ("row", {"op": "update", "table": "command", "match": {"id": 8}, "values": {"payload": {}}}),
                     ("row", {"op": "update", "table": "trade", "match": {"id": 9}, "values": {"applied_at": "t"}}),
                     ("row", {"op": "update", "table": "command", "match": {"id": 7}, "values": {"applied_at": "t"}})])
    assert s.applied == {"7"}


# ---------------------------------------------------------------- the start


def test_a_research_store_numbers_from_one_and_starts_empty():
    s = JournalStore(Journal(":memory:"))
    assert s.insert("run", {"status": "running"})["id"] == 1
    st = JournalStore(Journal(":memory:")).state()
    assert st["prev_hash"] is None and st["max_id"] == 0
    assert s.snapshot_from is None and s.snapshot_problem is None


def test_the_breaker_waits_30_seconds_by_default():
    t = [100.0]

    class Down:
        def select(self, table, params):
            raise StoreError("GET: Connection refused")

    s = JournalStore(Journal(":memory:"), Down(), mono=lambda: t[0])
    with pytest.raises(StoreError):
        s.select("command", {})
    t[0] = 129.99
    assert not s.remote_ok()
    t[0] = 130.0
    assert s.remote_ok()


def snapshot_journal():
    j = Journal(":memory:")
    s = JournalStore(j)
    s.insert("run", {"status": "running"})
    s.insert("halt", {"kind": "a"})
    snap = s.snapshot()
    s.insert("halt", {"kind": "b"})
    return j, snap


def test_a_start_from_the_snapshot_folds_only_what_came_after_and_equals_a_full_fold():
    j, snap = snapshot_journal()
    s = JournalStore(j)
    assert s.snapshot_from == snap["seq"] and s.snapshot_problem is None
    full = JournalStore(j, snapshots=False)
    assert full.snapshot_from is None
    assert s.state() == full.state()
    assert [r["kind"] for r in full.tables["halt"]] == ["a", "b"] and len(full.tables["run"]) == 1


def test_a_snapshot_is_written_with_an_empty_reason_by_default():
    j, _ = snapshot_journal()
    assert j.last("snapshot")[3]["reason"] == ""


def test_import_and_adopt_entries_are_folded_and_rows_after_them_too():
    _, s = store_of([("import", ins("run", {"id": 3, "status": "running"})),
                     ("bootstrap", {"run_id": 3, "rows": 1, "known": {"def": 1}, "epochs": {}}),
                     ("adopt", {"known": {"abc": 4}, "epochs": {"9": 2}, "id_floor": 10}),
                     ("row", ins("halt", {"id": 11, "kind": "k"}))])
    assert [r["id"] for r in s.tables["run"]] == [3] and [r["id"] for r in s.tables["halt"]] == [11]
    assert s.known_journals == {"def": 1, "abc": 4} and s.known_epochs == {9: 2}


def test_a_read_only_journal_is_folded_from_its_entries():
    j, _ = snapshot_journal()
    j.append("row", ins("ledger", {"id": 90, "ts": "t1"}))
    s = JournalStore(ReadOnly(j), keep=lambda t: t != "ledger")
    assert s.snapshot_from is None  # its `last` is a number: no snapshot read
    assert [r["kind"] for r in s.tables["halt"]] == ["a", "b"]
    assert s.select("ledger", {}) == [{"id": 90, "ts": "t1"}]


# ---------------------------------------------------------------- reads and writes


def test_a_table_not_kept_is_read_from_its_row_and_import_entries_only():
    _, s = store_of([("import", ins("ledger", {"id": 1, "ts": "t0"})),
                     ("row", ins("ledger", {"id": 2, "ts": "t1"})),
                     ("replica_poison", {"seq": 2, "table": "ledger", "op": "insert", "row": {"id": 2, "ts": "t1"}})],
                    keep=lambda t: t != "ledger")
    assert s.select("ledger", {}) == [{"id": 1, "ts": "t0"}, {"id": 2, "ts": "t1"}]


def test_lists_of_rows_are_inserted_and_upserted_row_by_row():
    s = JournalStore(Journal(":memory:"))
    got = s.insert("halt", [{"kind": "a"}, {"kind": "b"}])
    assert [(r["id"], r["kind"]) for r in got] == [(1, "a"), (2, "b")]
    s.upsert("gate_random", [{"run_id": 1, "session": "d", "strategy": "s", "v": 1},
                             {"run_id": 1, "session": "d", "strategy": "t", "v": 2}], "run_id,session,strategy")
    assert [r["v"] for r in s.tables["gate_random"]] == [1, 2]


def test_a_remote_table_is_inserted_in_supabase_with_its_answer_asked_for():
    calls = []

    class Remote:
        def insert(self, table, row, returning=True):
            calls.append((table, row, returning))
            return {"id": 1}

    s = JournalStore(Journal(":memory:"), Remote())
    assert s.insert("command", {"kind": "pause"}) == {"id": 1}
    assert calls == [("command", {"kind": "pause"}, True)]


def test_mark_applied_keeps_the_command_id_as_text():
    s = JournalStore(Journal(":memory:"))
    s.insert("command", {"kind": "pause"})
    s.mark_applied(1)
    assert s.state()["applied"] == ["1"]


def test_a_live_store_counts_only_ids_of_its_own_range():
    j = Journal(":memory:")
    lo, hi = j.id_base, j.id_base + ID_SPAN
    j.append("import", ins("run", {"id": lo - 5}))  # another journal's, below
    j.append("import", ins("run", {"id": hi}))  # the next journal's first id
    s = JournalStore(j, live=True)
    assert s.state()["max_id"] == lo
    j.append("import", ins("run", {"id": lo + 3}))
    assert JournalStore(j, live=True).state()["max_id"] == lo + 3


def test_a_research_store_counts_every_id():
    _, s = store_of([("row", ins("run", {"id": ID_SPAN + 5}))])
    assert s.state()["max_id"] == ID_SPAN + 5


# ---------------------------------------------------------------- event


def test_an_event_row_carries_its_hash_over_the_chain_time_kind_and_sorted_payload():
    s = JournalStore(Journal(":memory:"))
    s.event("engine_start", {"b": 1, "a": [1, 2]}, 4)
    s.event("engine_start", {"c": None}, 4)
    e1, e2 = s.tables["event"]
    assert set(e1) == {"id", "ts", "run_id", "type", "payload", "prev_hash", "hash"}
    assert e1["ts"].endswith("+00:00") and e1["run_id"] == 4 and e1["type"] == "engine_start"
    want1 = hashlib.sha256(f'|{e1["ts"]}|engine_start|{json.dumps({"a": [1, 2], "b": 1})}'.encode()).hexdigest()
    assert e1["prev_hash"] is None and e1["hash"] == want1
    want2 = hashlib.sha256(f'{want1}|{e2["ts"]}|engine_start|{json.dumps({"c": None})}'.encode()).hexdigest()
    assert e2["prev_hash"] == want1 and e2["hash"] == want2 and s.state()["prev_hash"] == want2


def test_an_unregistered_name_is_followed_by_one_warning_event(monkeypatch):
    monkeypatch.setattr(event_names, "STRICT", False)
    monkeypatch.setattr(event_names, "_said", set())  # "the first time in this process": a fresh process
    s = JournalStore(Journal(":memory:"))
    s.event("qa546_never_registered", {"x": 1}, 2)
    assert [(e["type"], e["run_id"]) for e in s.tables["event"]] == [("qa546_never_registered", 2),
                                                                      ("unregistered_event", 2)]
    assert s.tables["event"][1]["payload"]["name"] == "qa546_never_registered"


# ---------------------------------------------------------------- observe / verify_identity / bootstrap


class Seen:
    """Supabase for the start's checks: answers by table, records every select in order. `fail(table)` gives the
    exception a select of that table raises."""

    def __init__(self, heartbeat=None, by_table=None, fail=None, run=None):
        self.calls: list[tuple] = []
        self.hb, self.by, self.fail, self.run = heartbeat, by_table or {}, fail or (lambda t: None), run

    def select(self, table, params):
        self.calls.append((table, dict(params)))
        e = self.fail(table)
        if e is not None:
            raise e
        if table == "heartbeat":
            return [{"detail": self.hb}] if self.hb else []
        return [dict(r) for r in self.by.get(table, [])][int(params.get("offset", 0)):]

    def active_run(self):
        e = self.fail("run")
        if e is not None:
            raise e
        return self.run


PRE_0018 = StoreError('GET segment -> 400: {"code":"42703","message":"column segment.jseq does not exist"}')


def pre_0018(t):
    return PRE_0018 if t != "heartbeat" else None


def test_observe_asks_each_table_for_its_newest_row_and_this_journals_range():
    j = Journal(":memory:")
    r = Seen()
    JournalStore(j, r, live=True).observe("engine")
    lo, hi = j.id_base, j.id_base + ID_SPAN
    want = [("heartbeat", {"process": "eq.engine"})]
    for t in sorted(JSEQ_TABLES):
        want += [(t, {"select": "jseq", "jseq": "not.is.null", "order": "id.desc", "limit": "1"}),
                 (t, {"select": "*", "and": f"(jseq.gte.{lo},jseq.lt.{hi})", "order": "jseq.desc",
                      "limit": "1"})]  # #1442: the whole row, compared with this file's entry of that number
    want += [(t, {"select": "id", "and": f"(id.gte.{lo},id.lt.{hi})", "order": "id.desc", "limit": "1"})
             for t in sorted(ID_TABLES)]
    assert r.calls == want


def test_an_unreadable_supabase_is_named_in_160_characters():
    text = "GET heartbeat: " + "u" * 300
    s = JournalStore(Journal(":memory:"), Seen(fail=lambda t: StoreError(text)))
    with pytest.raises(IdentityUnreadable) as e:
        s.verify_identity()
    assert str(e.value) == f"Supabase cannot be read to check the journal ({text[:160]}). Not starting."


def test_before_0018_a_fresh_research_journal_is_the_newest():
    s = JournalStore(Journal(":memory:"), Seen(fail=pre_0018))
    assert s.verify_identity()["ok"] is True


def test_adopting_before_0018_skips_nothing_and_floors_the_ids_at_what_the_store_has():
    j = Journal(":memory:")
    s = JournalStore(j, Seen(heartbeat={"journal": {"id": "f" * 32, "seq": 3}, "host": "mini"}, fail=pre_0018))
    with pytest.raises(IdentityError, match="stale standby: another journal"):
        s.verify_identity()
    got = s.verify_identity(adopt=True)
    assert got["adopted"][0].startswith("stale standby")
    body = j.last("adopt")[3]
    assert (body["skipped_to"], body["id_floor"]) == (0, 0)
    assert s.known_journals == {"f" * 32: 3}


def test_every_problem_is_named_in_the_refusal():
    j = Journal(":memory:")
    lo = j.id_base
    r = Seen(heartbeat={"journal": {"id": j.journal_id, "seq": 5}}, by_table={"halt": [{"jseq": lo + 7}]})
    s = JournalStore(j, r, live=True)
    with pytest.raises(IdentityError) as e:
        s.verify_identity()
    assert ("at entry 5, but the file ends at entry 0; restored backup: Supabase holds rows of this journal up to "
            "entry 7") in str(e.value)


def test_a_bootstrap_that_cannot_read_supabase_names_the_error_in_160_characters():
    text = "GET run: " + "b" * 300
    s = JournalStore(Journal(":memory:"), Seen(fail=lambda t: StoreError(text)))
    with pytest.raises(BootstrapError) as e:
        s.bootstrap()
    assert str(e.value).startswith(f"The journal is new and Supabase cannot be read ({text[:160]}). The engine")


def test_a_bootstrap_imports_rows_in_id_order_rows_without_an_id_first():
    run = {"id": 4, "status": "running"}
    s = JournalStore(Journal(":memory:"), Seen(run=run, by_table={"daily_result": [{"id": 1, "session": "b"},
                                                                                   {"session": "a"}]}))
    assert s.bootstrap()["imported"] == 3
    assert [r["session"] for r in s.tables["daily_result"]] == ["a", "b"]


TIP = {"select": "hash", "writer": "is.null", "order": "id.desc", "limit": "1"}


class Chained(Seen):
    """Supabase whose engine's newest event (writer null, E36-8 #1592) has hash `h9`, answered only to the query for it
    (no event is imported)."""

    def select(self, table, params):
        if table == "event" and params == TIP:
            self.calls.append((table, dict(params)))
            return [{"hash": "h9"}]
        return super().select(table, params)


def test_a_bootstrap_without_imported_events_chains_on_from_supabases_newest_event():
    # no event is imported, so this holds before and after #1112's fix (#1116): one answer either way
    j = Journal(":memory:")
    r = Chained(run={"id": 4, "status": "running"})
    s = JournalStore(j, r, live=True)
    s.bootstrap()
    assert ("event", TIP) in r.calls
    assert j.last("bootstrap")[3]["prev_hash"] == "h9"
    assert s.state()["prev_hash"] == "h9"
    assert JournalStore(j, None, live=True).state()["prev_hash"] == "h9"  # a restart folds the same


# ---------------------------------------------------------------- snapshots (the second trial of this pass: the
# lines the first tests reached for the first time)


def snap_body(j):
    return copy.deepcopy(j.last("snapshot")[3])


def with_snapshot(j, body):
    j.append("snapshot", body)
    return JournalStore(j)


def test_a_snapshot_that_cannot_be_used_says_why():
    j, _ = snapshot_journal()
    good = snap_body(j)
    st = good["state"]
    cases = [({**good, "v": 2}, "version 2"),
             ({**good, "digest": "0" * 64}, "its digest does not match its state"),
             ({**good, "id_base": 5}, "taken by a store with other settings"),
             ({**good, "upto": "3"}, "it covers entries up to '3'"),
             (None, "it covers entries up to {seq}")]  # up to the snapshot's own entry
    for body, why in cases:
        if body is None:
            body, why = {**good, "upto": j.last_seq() + 1}, why.format(seq=j.last_seq() + 1)
        s = with_snapshot(j, body)
        seq = j.last_seq()
        assert s.snapshot_from is None
        assert s.snapshot_problem == f"snapshot entry {seq} not used ({why}): every entry is folded"
    assert state_digest(st) == good["digest"]


def test_a_snapshot_up_to_the_entry_before_it_or_of_an_empty_journal_is_used():
    j = Journal(":memory:")
    s = JournalStore(j)
    s.snapshot()  # of nothing: up to entry 0
    assert JournalStore(j).snapshot_from == 1 and JournalStore(j).snapshot_problem is None
    s.insert("halt", {"kind": "a"})
    got = s.snapshot("month")
    assert got == {"seq": 3, "upto": 2, "digest": j.last("snapshot")[3]["digest"], "rows": 1}
    assert JournalStore(j).snapshot_from == 3


def test_a_start_from_a_snapshot_keeps_the_other_journals_it_knew():
    j = Journal(":memory:")
    j.append("adopt", {"known": {"abc": 4}, "epochs": {"9": 2}})
    s = JournalStore(j)
    assert s.state()["known_epochs"] == {"9": 2}
    s.snapshot()
    t = JournalStore(j)
    assert t.snapshot_from == 2 and t.known_journals == {"abc": 4} and t.known_epochs == {9: 2}


def lying_snapshot(**change):
    """A journal whose newest snapshot is whole (its digest matches) but says something the entries do not."""
    j, _ = snapshot_journal()
    body = snap_body(j)
    st = body["state"]
    for k, v in change.items():
        st[k] = v
    body["digest"] = state_digest(st)
    j.append("snapshot", body)
    return j


def test_a_snapshot_is_checked_against_a_fold_that_ignores_snapshots():
    j = lying_snapshot(tables={}, prev_hash="h-lie")  # it lost the rows before it, and names another chain head
    s = JournalStore(j)
    assert s.snapshot_from == j.last_seq() and [r["kind"] for r in s.tables["halt"]] == ["b"]
    with pytest.raises(SnapshotMismatch) as e:
        s.snapshot()
    assert str(e.value).endswith(f"up to entry {j.last_seq()} in prev_hash, tables (tables: halt, run)")


def test_a_mismatch_outside_the_tables_names_no_table():
    j = lying_snapshot(prev_hash="h-lie")
    with pytest.raises(SnapshotMismatch) as e:
        JournalStore(j).snapshot()
    assert str(e.value).endswith(f"up to entry {j.last_seq()} in prev_hash")


def test_a_live_store_is_checked_against_a_live_fold():
    j = Journal(":memory:")
    j.append("import", ins("run", {"id": j.id_base + ID_SPAN + 1, "status": "running"}))  # the next journal's id
    s = JournalStore(j, live=True)
    assert s.snapshot()["rows"] == 1  # a research fold would count that id as its own: no mismatch here


def test_a_research_store_with_its_own_id_base_is_checked_against_the_same():
    s = JournalStore(Journal(":memory:"), id_base=100)
    assert s.snapshot()["upto"] == 0


def test_a_read_only_journal_asks_for_its_first_snapshot():
    j, _ = snapshot_journal()
    assert JournalStore(ReadOnly(j)).snapshot_due(datetime(2026, 8, 3, tzinfo=UTC)) == "first"


def test_a_snapshot_is_due_by_the_utc_month(monkeypatch):
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        j = Journal(":memory:", now=lambda: datetime(2026, 9, 1, 1, 0, tzinfo=UTC))
        s = JournalStore(j)
        s.insert("halt", {"kind": "a"})
        s.snapshot()
        assert s.snapshot_due(datetime(2026, 9, 1, 2, 0, tzinfo=UTC)) is None  # 22:00 on 31 Aug in New York
        assert s.snapshot_due(datetime(2026, 10, 1, 0, 0, tzinfo=UTC)) == "month"
    finally:
        monkeypatch.undo()
        time.tzset()


def test_a_remote_insert_passes_on_returning_and_the_live_store_its_settings():
    calls = []

    class Remote:
        def insert(self, table, row, returning=True):
            calls.append(returning)

    r = Remote()
    s = live_store(Journal(":memory:"), r, breaker_s=5.0)
    assert s.remote is r and s.breaker_s == 5.0 and s.id_base == s.journal.id_base
    s.insert("command", {"kind": "pause"}, returning=False)
    assert calls == [False]
    assert {"ledger"} == J.MINUTE_TABLES and s.select("ledger", {}) == []
