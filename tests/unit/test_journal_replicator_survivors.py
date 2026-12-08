"""#546 (weekly mutation testing), sixth pass on `engine/journal.py` (8 Dec 2026, main @ 3e5c0f4): the replicator.

Written for the survivors of the branch trial of 8 Dec 2026 (journal: 482 of 2,956). Each test reads what the
replicator sends to Supabase, call by call, on a recording fake (`Sb`), and what it keeps for the engine:

- `detect`: the two reads that tell 0018 from before it, on the quick client, and the error it keeps;
- `_pump`: at most `max_n` entries a pass, the count it keeps, an error that stays until a row goes out;
- `_send_0018`: the stop-state fallback (#339), the minute row's `multi_day` column (#384) and its retry hour, the
  key a duplicate is read back by (`_settle`), and the end of the fallback (`_multi_day_back`);
- `_settle`: the conflict it records, field by field;
- `_poison`: the poison record of an update and of an upsert, and the alarm again an hour later;
- `_send` (before 0018): the minute row without `multi_day`, the id map, the duplicate read back by natural key;
- `_translate`, `start` / `stop`, `send`, `_stop_state_missing`.
"""

from __future__ import annotations

import time

from kaibot.engine import journal as J
from kaibot.engine.journal import SCHEMA_0018, SCHEMA_PRE_0018, Journal, Replicator
from kaibot.engine.store import StoreError


class Sb:
    """Supabase as the replicator meets it: every call recorded in order. `fail(call)` gives the exception a call
    raises (None: it succeeds); `found[table]`: what a select returns; `answer(table, row)`: an insert's answer."""

    def __init__(self, fail=None, found=None, answer=None):
        self.calls: list[tuple] = []
        self.fail = fail or (lambda call: None)
        self.found = found or {}
        self.answer = answer

    def _do(self, call):
        self.calls.append(call)
        e = self.fail(call)
        if e is not None:
            raise e

    def insert(self, table, row, returning=True):
        self._do(("insert", table, dict(row), returning))
        return self.answer(table, row) if self.answer else None

    def update(self, table, match, values):
        self._do(("update", table, dict(match), dict(values)))

    def upsert(self, table, row, on_conflict):
        self._do(("upsert", table, dict(row), on_conflict))

    def select(self, table, params):
        self._do(("select", table, dict(params)))
        return [dict(r) for r in self.found.get(table, [])]


def rep_with(ops, remote, schema=SCHEMA_0018):
    j = Journal(":memory:")
    for op in ops:
        j.append("row", op)
    return j, Replicator(j, remote, schema=schema)


def halts(n, first=1):
    return [{"op": "insert", "table": "halt", "row": {"id": first + i, "kind": "k"}} for i in range(n)]


def dup(table, key=""):
    """PostgREST's unique violation; `key`: Postgres's `Key (...)=(...)` text naming the columns that clashed."""
    return StoreError(f'POST {table} -> 409: {{"code":"23505","details":"{key}",'
                      f'"message":"duplicate key value violates unique constraint"}}')


def refused(code, text="refused"):
    return StoreError(f'POST t -> 400: {{"code":"{code}","message":"{text}"}}')


# ---------------------------------------------------------------- detect


def test_detect_asks_the_quick_client_for_one_row_of_each_0018_table():
    main, quick = Sb(), Sb()
    main.quick = lambda: quick
    rep = Replicator(Journal(":memory:"), main)
    assert rep.detect() == SCHEMA_0018
    assert main.calls == []  # the start must not wait on the slow client
    assert quick.calls == [("select", "ledger_day", {"select": "run_id", "limit": "1"}),
                           ("select", "segment", {"select": "jseq", "limit": "1"})]


def test_detect_keeps_the_error_of_a_supabase_that_does_not_answer():
    text = "GET ledger_day: <urlopen error [Errno 111] Connection refused> " + "x" * 400
    rep = Replicator(Journal(":memory:"), Sb(fail=lambda c: StoreError(text)))
    assert rep.detect() is None and rep.schema is None
    assert rep.last_error == f"StoreError: {text}"[:300]
    assert len(rep.last_error) == 300


# ---------------------------------------------------------------- _pump


def test_a_pass_sends_at_most_max_n_entries_and_counts_them():
    r = Sb()
    j, rep = rep_with(halts(5), r)
    assert rep.pump(1) == 1 and rep.sent == 1 and j.cursor("supabase") == 1
    assert rep.pump(2) == 2 and rep.sent == 3 and j.cursor("supabase") == 3
    assert [c[2]["jseq"] for c in r.calls] == [j.jseq(1), j.jseq(2), j.jseq(3)]
    assert rep.pump() == 2 and rep.sent == 5 and rep.pending() == 0


def test_a_pass_that_sends_clears_the_error_of_the_pass_before():
    down = [True]
    r = Sb(fail=lambda c: StoreError("POST halt: Connection refused") if down[0] else None)
    _, rep = rep_with(halts(2), r)
    assert rep.pump() == 0 and rep.last_error == "StoreError: POST halt: Connection refused"
    down[0] = False
    assert rep.pump() == 2 and rep.last_error is None


def test_the_kept_error_names_its_type_and_is_cut_at_300_characters():
    text = "POST halt: timed out " + "y" * 400
    _, rep = rep_with(halts(1), Sb(fail=lambda c: StoreError(text)))
    assert rep.pump() == 0
    assert rep.last_error == f"StoreError: {text}"[:300] and len(rep.last_error) == 300


def test_an_error_stays_until_a_row_goes_out():
    _, rep = rep_with([], Sb())
    rep.last_error = "JournalCorrupt: entry 3 fails its checksum"
    assert rep.pump() == 0
    assert rep.last_error == "JournalCorrupt: entry 3 fails its checksum"


# ---------------------------------------------------------------- the stop-state fallback (#339)


def stop_state_refusal():
    return StoreError('PATCH ledger_position -> 400: {"code":"23514","message":"new row for relation '
                      '\\"ledger_position\\" violates check constraint \\"ledger_position_stop_state_check\\""}'
                      + " " + "s" * 200)


def test_a_refused_none_by_design_update_goes_again_as_missing():
    op = {"op": "update", "table": "ledger_position", "match": {"run_id": 1, "symbol": "AAA"},
          "values": {"stop_state": "none_by_design", "qty": 3}}
    r = Sb(fail=lambda c: stop_state_refusal() if c[3].get("stop_state") == "none_by_design" else None)
    j, rep = rep_with([op], r)
    assert rep.pump() == 1 and rep.last_error is None
    assert r.calls == [("update", "ledger_position", {"run_id": 1, "symbol": "AAA"},
                        {"stop_state": "none_by_design", "qty": 3}),
                       ("update", "ledger_position", {"run_id": 1, "symbol": "AAA"},
                        {"stop_state": "missing", "qty": 3})]
    assert rep.stop_state_fallback
    want = {"seq": 1, "table": "ledger_position", "error": str(stop_state_refusal())[:200],
            "action": "apply migrations/0028_stop_none_by_design.sql; until then Supabase's rows say 'missing'"}
    assert rep.take_fallbacks() == [want]
    assert [b for _, _, _, b in j.entries(kinds=("replica_fallback",))] == [want]


def test_any_other_refusal_of_an_update_pauses_replication():
    op = {"op": "update", "table": "trade", "match": {"id": 4}, "values": {"exit_ts": "x"}}
    r = Sb(fail=lambda c: StoreError("PATCH trade -> 503: unavailable"))
    _, rep = rep_with([op], r)
    assert rep.pump() == 0 and len(r.calls) == 1
    assert rep.last_error == "StoreError: PATCH trade -> 503: unavailable" and not rep.stop_state_fallback


# ---------------------------------------------------------------- the minute row's `multi_day` (#384)

MD_MISSING = ('POST ledger -> 400: {"code":"PGRST204","message":"Could not find the \'multi_day\' column of '
              '\'ledger\' in the schema cache"}')


def minute(ts, md=True, table="ledger"):
    row = {"run_id": 1, "ts": ts, "cash": 100.0}
    if md:
        row["multi_day"] = {"AAA": 2}
    return {"op": "insert", "table": table, "row": row}


class NoMultiDay(Sb):
    """Supabase whose `ledger` has no `multi_day` column while `missing` is True."""

    def __init__(self):
        super().__init__(fail=self._refuse)
        self.missing = True

    def _refuse(self, call):
        if call[0] == "insert" and "multi_day" in call[2] and self.missing:
            return StoreError(MD_MISSING + " " + "p" * 200)
        return None

    def sent(self):
        return [(c[1], c[2]["ts"], "multi_day" in c[2]) for c in self.calls if c[0] == "insert"]


def test_without_the_column_minute_rows_go_without_it_for_an_hour_then_with_it_again():
    r = NoMultiDay()
    j, rep = rep_with([minute("t1")], r)
    t = [1000.0]
    rep.clock = lambda: t[0]
    assert rep.pump() == 1
    assert r.sent() == [("ledger", "t1", True), ("ledger", "t1", False)]  # refused, then without the column
    assert r.calls[1][3] is False  # the row without the column: no answer asked for either
    assert rep.multi_day_fallback and rep.status()["multi_day_fallback"]
    want = {"seq": 1, "table": "ledger", "error": (MD_MISSING + " " + "p" * 200)[:200],
            "event": "multi_day_column_missing",
            "action": "apply migrations/0034_ledger_multi_day.sql; until then the minute rows go without "
                      "multi_day (retried hourly, no restart needed)"}
    assert rep.take_fallbacks() == [want]
    assert [b for _, _, _, b in j.entries(kinds=("replica_fallback",))] == [want]

    j.append("row", minute("t2"))
    t[0] = 1000.0 + J.MULTI_DAY_RETRY_S - 1  # within the hour: no second refusal, the column is left out
    assert rep.pump() == 1
    assert r.sent()[2:] == [("ledger", "t2", False)]

    r.missing = False  # migration 0034 applied
    j.append("row", minute("t3"))
    t[0] = 1000.0 + J.MULTI_DAY_RETRY_S  # the hour is up: tried with the column, which Supabase takes
    assert rep.pump() == 1
    assert r.sent()[3:] == [("ledger", "t3", True)]
    assert rep.multi_day_fallback is False and rep.status()["multi_day_fallback"] is False  # the fallback is over


def test_a_minute_row_goes_with_multi_day_before_any_fallback():
    r = Sb()
    _, rep = rep_with([minute("t1")], r)
    rep.clock = lambda: 0.0
    assert rep.pump() == 1
    assert r.calls == [("insert", "ledger", {"run_id": 1, "ts": "t1", "cash": 100.0, "multi_day": {"AAA": 2}},
                        False)]


def test_other_errors_of_a_minute_row_are_not_the_missing_column():
    # an answer that names multi_day but is no "column missing": replication pauses on it, no fallback
    r = Sb(fail=lambda c: StoreError('POST ledger -> 500: {"message":"trigger on multi_day failed"}'))
    _, rep = rep_with([minute("t1")], r)
    assert rep.pump() == 0 and len(r.calls) == 1 and not rep.multi_day_fallback
    # another table's refusal naming a missing multi_day column is not the minute row's fallback either
    r = Sb(fail=lambda c: StoreError(MD_MISSING) if c[0] == "insert" else None)
    _, rep = rep_with([minute("s1", table="ledger_day")], r)
    assert rep.pump() == 0 and len(r.calls) == 1 and not rep.multi_day_fallback
    # a minute row without the column that Supabase finds a duplicate of: settled, never a fallback
    r = Sb(fail=lambda c: dup("ledger") if c[0] == "insert" else None,
           found={"ledger": [{"run_id": 1, "ts": "t1", "cash": 100.0}]})
    _, rep = rep_with([minute("t1", md=False)], r)
    assert rep.pump() == 1 and not rep.multi_day_fallback and rep.conflicts == 0


def test_only_a_minute_row_sent_with_its_column_ends_the_fallback():
    r = Sb()
    j, rep = rep_with([], r)
    rep.clock = lambda: 10.0
    rep.multi_day_fallback = True
    j.append("row", halts(1)[0])
    j.append("row", minute("t1", md=False))
    assert rep.pump() == 2 and rep.multi_day_fallback  # neither says the column is there
    j.append("row", minute("t2"))
    assert rep.pump() == 1 and not rep.multi_day_fallback


# ---------------------------------------------------------------- duplicates: the key read back (_settle)


def test_a_duplicate_without_key_text_is_read_back_by_the_tables_key():
    # an id table by its id, a jseq table by the entry's jseq, the rest by their natural key
    order = {"id": 5, "client_order_id": "c-1", "qty": 2}
    day = {"run_id": 1, "session": "2026-08-03", "cash": 10.0}
    ops = [{"op": "insert", "table": "order", "row": order}, halts(1, first=9)[0],
           {"op": "insert", "table": "ledger_day", "row": day}]
    j = Journal(":memory:")
    for op in ops:
        j.append("row", op)
    r = Sb(fail=lambda c: dup(c[1]) if c[0] == "insert" else None,
           found={"order": [order], "halt": [{"kind": "k", "jseq": j.jseq(2)}], "ledger_day": [day]})
    rep = Replicator(j, r, schema=SCHEMA_0018)
    assert rep.pump() == 3 and rep.conflicts == 0
    assert [c for c in r.calls if c[0] == "select"] == [
        ("select", "order", {"id": "eq.5", "limit": "1"}),
        ("select", "halt", {"jseq": f"eq.{j.jseq(2)}", "limit": "1"}),
        ("select", "ledger_day", {"run_id": "eq.1", "session": "eq.2026-08-03", "limit": "1"})]


def test_the_key_postgres_names_is_the_one_read_back():
    order = {"id": 5, "client_order_id": "c-1", "qty": 2}
    r = Sb(fail=lambda c: dup("order", "Key (client_order_id)=(c-1) already exists.") if c[0] == "insert" else None,
           found={"order": [order]})
    _, rep = rep_with([{"op": "insert", "table": "order", "row": order}], r)
    assert rep.pump() == 1 and rep.conflicts == 0
    assert r.calls[1] == ("select", "order", {"client_order_id": "eq.c-1", "limit": "1"})


def test_a_conflict_is_recorded_field_by_field_and_counted():
    err = dup("pos_note", "Key (a, b)=(1, 2) already exists. " + "z" * 300)
    row = {"a": 1, "c": "x"}  # the clashing key names a column the row does not have: nothing to read back
    r = Sb(fail=lambda c: err if c[0] == "insert" else None)
    j, rep = rep_with([{"op": "insert", "table": "pos_note", "row": row}], r)
    assert rep.pump() == 1 and [c[0] for c in r.calls] == ["insert"]
    want = {"seq": 1, "table": "pos_note", "key": {"a": 1, "b": None}, "reason": "duplicate key, row not found",
            "sent": row, "stored": None, "error": str(err)[:200]}
    assert rep.take_conflicts() == [want]
    assert [b for _, _, _, b in j.entries(kinds=("replica_conflict",))] == [want]
    assert rep.conflicts == 1


def test_a_duplicate_with_no_key_at_all_is_a_conflict_not_a_stop():
    r = Sb(fail=lambda c: dup("pos_note") if c[0] == "insert" else None)
    _, rep = rep_with([{"op": "insert", "table": "pos_note", "row": {"a": 1}}] * 2, r)
    assert rep.pump() == 2 and rep.conflicts == 2 and rep.last_error is None
    got = rep.take_conflicts()
    assert [(c["key"], c["reason"], c["stored"]) for c in got] == [({}, "duplicate key, row not found", None)] * 2


def test_a_key_found_empty_or_holding_another_row():
    err = dup("ledger_day", "Key (run_id, session)=(1, 2026-08-03) already exists.")
    day = {"run_id": 1, "session": "2026-08-03", "cash": 10.0}
    other = {**day, "cash": 11.0}
    for found, reason, stored in (([], "duplicate key, row not found", None),
                                  ([other], "a different row holds this key", other)):
        r = Sb(fail=lambda c: err if c[0] == "insert" else None, found={"ledger_day": found})
        _, rep = rep_with([{"op": "insert", "table": "ledger_day", "row": day}], r)
        assert rep.pump() == 1
        (c,) = rep.take_conflicts()
        assert (c["key"], c["reason"], c["stored"]) == ({"run_id": 1, "session": "2026-08-03"}, reason, stored)


# ---------------------------------------------------------------- poison (M9 1.12)

ACTION = ("Supabase lacks this row; fix the cause (a migration not applied, a constraint), then send the journal "
          "again with the engine stopped: python -m kaibot.engine.journal --rebuild")


def poison_after_refusals(op, err):
    t = [0.0]
    r = Sb(fail=lambda c: err if c[0] != "select" else None)
    j, rep = rep_with([op], r)
    rep.clock = lambda: t[0]
    for _ in range(J.POISON_AFTER_N):
        rep.pump()
        t[0] += J.POISON_AFTER_S / 2
    return j, rep, t


def test_a_poison_update_is_recorded_with_its_values_and_match():
    err = refused("23502", "null value in column \\\"qty\\\" " + "q" * 400)
    op = {"op": "update", "table": "trade", "match": {"id": 7}, "values": {"qty": None}}
    j, rep, _ = poison_after_refusals(op, err)
    assert rep.poisons == 1 and rep.pending() == 0
    want = {"seq": 1, "table": "trade", "op": "update", "error": str(err)[:300], "code": "23502",
            "attempts": J.POISON_AFTER_N, "first_of_its_kind": True, "values": {"qty": None}, "match": {"id": 7},
            "action": ACTION}
    assert rep.take_poisons() == [want]
    assert [b for _, _, _, b in j.entries(kinds=("replica_poison",))] == [want]


def test_a_poison_upsert_is_recorded_with_its_row():
    row = {"run_id": 1, "session": "2026-08-03", "strategy": "s", "symbol": "AAA", "qty": -1}
    op = {"op": "upsert", "table": "ledger_position", "row": row, "on_conflict": "run_id,session,strategy,symbol"}
    _, rep, _ = poison_after_refusals(op, refused("23514"))
    (p,) = rep.take_poisons()
    assert p["op"] == "upsert" and p["row"] == row and "values" not in p and "match" not in p


def test_the_same_cause_is_announced_again_after_exactly_an_hour():
    err = refused("23502")
    j, rep, t = poison_after_refusals(halts(1)[0], err)
    first = t[0] - J.POISON_AFTER_S / 2  # the time of the poison
    assert len(rep.take_poisons()) == 1
    j.append("row", halts(1, first=2)[0])
    assert rep.pump() == 1 and rep.take_poisons() == []  # same cause, minutes later: skipped, not announced
    j.append("row", halts(1, first=3)[0])
    t[0] = first + J.POISON_REALARM_S
    assert rep.pump() == 1
    assert [p["row"]["id"] for p in rep.take_poisons()] == [3]  # the third halt row, announced
    assert rep.poisons == 3


# ---------------------------------------------------------------- before 0018 (_send)


def test_before_0018_a_minute_row_goes_without_multi_day_or_id():
    ops = [minute("t1"), {"op": "insert", "table": "halt", "row": {"id": 3, "kind": "k", "multi_day": 1}}]
    r = Sb()
    _, rep = rep_with(ops, r, schema=SCHEMA_PRE_0018)
    assert rep.pump() == 2
    assert r.calls == [("insert", "ledger", {"run_id": 1, "ts": "t1", "cash": 100.0}, False),
                       ("insert", "halt", {"kind": "k", "multi_day": 1}, False)]


def test_before_0018_an_id_row_maps_the_database_id_and_is_sent_once():
    r = Sb(answer=lambda t, row: [{"id": 77}])
    j, rep = rep_with([{"op": "insert", "table": "run", "row": {"id": 5, "status": "running"}}], r,
                      schema=SCHEMA_PRE_0018)
    assert rep.pump() == 1
    assert r.calls == [("insert", "run", {"status": "running"}, True)]
    assert j.id_map("supabase") == {("run", 5): 77} and rep.ids == {("run", 5): 77}
    j.append("row", {"op": "insert", "table": "run", "row": {"id": 5, "status": "running"}})
    assert rep.pump() == 1 and len(r.calls) == 1  # sent already: not again


def test_before_0018_an_insert_answered_without_an_id_pauses():
    r = Sb(answer=lambda t, row: {"id": None})
    _, rep = rep_with([{"op": "insert", "table": "run", "row": {"id": 5}}], r, schema=SCHEMA_PRE_0018)
    assert rep.pump() == 0
    assert rep.last_error == "RuntimeError: insert into run returned no id"


def test_before_0018_a_duplicate_minute_row_is_read_back_by_its_natural_key():
    err = dup("ledger")
    r = Sb(fail=lambda c: err if c[0] == "insert" else None)
    _, rep = rep_with([minute("t1", md=False)], r, schema=SCHEMA_PRE_0018)
    assert rep.pump() == 1
    assert r.calls[1] == ("select", "ledger", {"run_id": "eq.1", "ts": "eq.t1", "limit": "1"})
    (c,) = rep.take_conflicts()
    assert c["reason"] == "duplicate key, row not found" and c["error"] == str(err)[:200]


# ---------------------------------------------------------------- _translate, start / stop, send


def test_updates_take_the_database_ids_of_their_references():
    r = Sb()
    ops = [{"op": "update", "table": "trade", "match": {"id": 9}, "values": {"order_id": 5}},
           {"op": "update", "table": "order", "match": {"client_order_id": "c-1"}, "values": {"status": "filled"}}]
    j, rep = rep_with(ops, r)
    rep.ids = {("order", 5): 99}
    assert rep.pump() == 2
    assert r.calls == [("update", "trade", {"id": 9}, {"order_id": 99}),
                       ("update", "order", {"client_order_id": "c-1"}, {"status": "filled"})]


def test_stop_without_start_sends_what_is_pending():
    r = Sb()
    _, rep = rep_with(halts(2), r)
    rep.stop(flush_s=2.0)
    assert rep.pending() == 0 and len(r.calls) == 2


def wait_sent(rep):
    t0 = time.monotonic()
    while rep.pending() and time.monotonic() - t0 < 5:
        time.sleep(0.01)
    return rep.pending() == 0


def test_the_thread_sends_and_stop_ends_it():
    r = Sb()
    j, rep = rep_with(halts(2), r)
    rep.start(every_s=0.01)
    assert rep._thread.name == "journal-replicator" and rep._thread.daemon  # never holds the process open
    assert wait_sent(rep) and rep.last_error is None
    j.append("row", halts(1, first=3)[0])  # a row written later goes on a later pass
    assert wait_sent(rep)
    rep.stop(flush_s=2.0)
    assert not rep._thread.is_alive()


def test_stop_with_nothing_to_send_returns_at_once():
    _, rep = rep_with([], Sb())
    t0 = time.monotonic()
    rep.stop(flush_s=3.0)
    assert time.monotonic() - t0 < 1.0


def test_send_puts_an_insert_with_its_jseq_and_no_answer_asked():
    r = Sb()
    J.send(r, 42, {"op": "insert", "table": "halt", "row": {"id": 1, "kind": "k"}})
    assert r.calls == [("insert", "halt", {"kind": "k", "jseq": 42}, False)]


def test_stop_state_missing_reads_the_row_of_an_upsert_and_the_values_of_an_update():
    e = stop_state_refusal()
    up = {"op": "upsert", "table": "ledger_position", "row": {"stop_state": "none_by_design"}, "on_conflict": "k"}
    upd = {"op": "update", "table": "ledger_position", "match": {"id": 1}, "values": {"stop_state": "none_by_design"}}
    assert J._stop_state_missing(up, e)["row"] == {"stop_state": "missing"}
    assert J._stop_state_missing(upd, e)["values"] == {"stop_state": "missing"}
    other = StoreError('PATCH ledger_position -> 400: {"code":"23514","message":"violates check \\"qty_check\\""}')
    assert J._stop_state_missing(upd, other) is None  # a check constraint, but not the stop state's
