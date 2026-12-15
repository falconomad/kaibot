"""#546 (weekly mutation testing): `engine/journal.py`, the journal's identity check at every start (`observe`,
`verify_identity`, B1 of the #117 review) and the first start's copy from Supabase (`bootstrap`). Tests against a
scripted Supabase (its rows filtered by the journal's own `select_rows`), so every query's filter, order and limit
matters:

- what Supabase says: the last heartbeat's journal (id, entry, host), the newest row of each jseq table by id among
  rows that have a jseq, and the highest entry and id of this journal's own range; before 0018 the heartbeat only;
- a restored backup (the heartbeat or Supabase's rows beyond the end of the file), a stale standby (another
  journal's heartbeat or rows newer than this one has seen), each alone, and the bounds exactly;
- the refusal's words, and `--adopt-journal`: the keys skipped past, the `adopt` entry, what is known after it,
  the event and the log line;
- the bootstrap: what it copies (the active run's rows, the live signals' gate runs and orders, every multi-day
  retirement), in what order, what it records, and that it is done once.
"""

from __future__ import annotations

import logging

import pytest

from kaibot.engine.journal import (
    ID_SPAN,
    JSEQ_TABLES,
    BootstrapError,
    IdentityError,
    IdentityUnreadable,
    Journal,
    JournalStore,
    select_rows,
)


class Supabase:
    """Rows per table, read with the journal's own filters. `fail`: every select of a table raises it."""

    def __init__(self, tables=None, hb=None, fail=None, run=None):
        self.tables = {k: list(v) for k, v in (tables or {}).items()}
        if hb is not None:
            self.tables["heartbeat"] = [{"process": "watchdog", "detail": {"journal": {"id": "w", "seq": 99}}},
                                        {"process": "engine", "detail": hb}]
        self.fail, self.run, self.reads = fail, run, []

    def select(self, table, params):
        self.reads.append((table, dict(params)))
        if self.fail is not None and table != "heartbeat":
            raise self.fail
        return [dict(r) for r in select_rows(self.tables.get(table, []), params)]

    def active_run(self):
        return self.run


def store(remote, path=":memory:"):
    return JournalStore(Journal(path), remote, live=True)


# ------------------------------------------------------------------ observe
def test_observe_reads_the_engines_heartbeat_and_its_journal():
    hb = {"journal": {"id": "abc", "seq": "12"}, "host": "mac-1"}
    st = store(Supabase(hb=hb))
    assert st.observe()["heartbeat"] == {"id": "abc", "seq": 12, "host": "mac-1"}
    assert st.observe("watchdog")["heartbeat"] == {"id": "w", "seq": 99, "host": None}


@pytest.mark.parametrize("hb, want", [
    ({"journal": {"id": "abc"}}, {"id": "abc", "seq": 0, "host": None}),
    ({"journal": {"id": "abc", "seq": None}, "host": "h"}, {"id": "abc", "seq": 0, "host": "h"}),
    ({"journal": {"seq": 4}}, None),
    ({"journal": {"id": "", "seq": 4}}, None),
    ({"journal": "abc"}, None),
    ({"host": "h"}, None),
    (["journal"], None),
    (None, None),
])
def test_a_heartbeat_without_a_journal_names_none(hb, want):
    assert store(Supabase(hb=hb)).observe()["heartbeat"] == want


def test_without_a_heartbeat_row_there_is_no_heartbeat():
    assert store(Supabase()).observe()["heartbeat"] is None


def test_observe_finds_the_newest_row_of_each_table_and_the_highest_of_this_journals_range():
    st = store(None)
    lo = st.journal.id_base
    other = (st.journal.epoch % 1000 + 7) * ID_SPAN
    st.remote = Supabase({
        # the newest row by id among those with a jseq: another journal's entry 7
        "event": [{"id": 5, "jseq": lo + 3}, {"id": 9, "jseq": other + 7}, {"id": 12, "jseq": None}],
        # by id, not by jseq: this journal's entry 5 is the newest; its highest entry is 8
        "fill": [{"id": 2, "jseq": lo + 5}, {"id": 1, "jseq": lo + 8}],
        "order": [{"id": lo + 9}, {"id": lo + 4}, {"id": lo + ID_SPAN + 1}, {"id": 77}],
        "trade": [{"id": lo + 2}],
    })
    out = st.observe()
    assert out["latest"] == {"event": divmod(other + 7, ID_SPAN), "fill": (st.journal.epoch, 5)}
    assert out["ours"] == {"seq": 8, "id": lo + 9}
    assert out["heartbeat"] is None


def test_observe_reads_every_jseq_table_and_finds_nothing_in_an_empty_supabase():
    remote = Supabase()
    st = store(remote)
    assert st.observe() == {"heartbeat": None, "latest": {}, "ours": {"seq": 0, "id": 0}}
    assert {t for t, p in remote.reads if p.get("select") == "jseq"} == set(JSEQ_TABLES)


def test_observe_before_0018_has_the_heartbeat_alone_and_other_failures_raise():
    hb = {"journal": {"id": "abc", "seq": 3}}
    missing = RuntimeError('GET segment -> 400: {"code":"42703","message":"column segment.jseq does not exist"}')
    assert store(Supabase(hb=hb, fail=missing)).observe() == {
        "heartbeat": {"id": "abc", "seq": 3, "host": None}, "latest": None, "ours": None}
    with pytest.raises(RuntimeError, match="timed out"):
        store(Supabase(hb=hb, fail=RuntimeError("GET segment: timed out"))).observe()


# ------------------------------------------------------------------ verify_identity
def test_without_supabase_there_is_nothing_to_verify():
    assert store(None).verify_identity() == {}


def test_supabase_unreadable_refuses_the_start():
    class Down(Supabase):
        def select(self, table, params):
            raise ConnectionError("refused")

    with pytest.raises(IdentityUnreadable) as e:
        store(Down()).verify_identity()
    assert str(e.value) == "Supabase cannot be read to check the journal (refused). Not starting."


def grown(n=3, remote=None):
    """A store whose journal has n entries."""
    st = store(remote)
    for i in range(n):
        st.journal.append("note", {"i": i})
    return st


def test_a_journal_that_is_the_newest_supabase_has_seen_is_verified():
    st = grown(2)
    # #1442: the row Supabase holds under entry 3 is the one this file's entry 3 sent
    st.journal.append("row", {"op": "insert", "table": "fill", "row": {"qty": 1}})
    me = st.journal.journal_id
    st.remote = Supabase({"fill": [{"id": 1, "jseq": st.journal.id_base + 3, "qty": 1}]},
                         hb={"journal": {"id": me, "seq": 3}})
    out = st.verify_identity()
    assert out == {"ok": True, "heartbeat": {"id": me, "seq": 3, "host": None},
                   "latest": {"fill": (st.journal.epoch, 3)}, "ours": {"seq": 3, "id": 0}}


def test_an_empty_journal_and_an_empty_supabase_are_verified_also_before_0018():
    assert store(Supabase()).verify_identity()["ok"] is True
    missing = RuntimeError("PGRST205 Could not find the table")
    assert store(Supabase(fail=missing)).verify_identity() == {"ok": True, "heartbeat": None, "latest": None,
                                                               "ours": None}


def refused(st, adopt=False):
    with pytest.raises(IdentityError) as e:
        st.verify_identity(adopt=adopt)
    return str(e.value)


def test_a_heartbeat_of_this_journal_beyond_the_end_of_the_file_is_a_restored_backup():
    st = grown(3)
    st.remote = Supabase(hb={"journal": {"id": st.journal.journal_id, "seq": 4}})
    msg = refused(st)
    assert msg == ("This journal is not the newest one Supabase has seen: restored backup: the engine's last "
                   "heartbeat came from this journal at entry 4, but the file ends at entry 3. Not starting (it "
                   "would trade on old state and its rows would collide in Supabase). See docs/ops/ledger.md 'Taking "
                   "over': move the file aside to start a fresh journal from Supabase, or, if this file is the true "
                   "state, start once with --adopt-journal.")


def test_another_journals_heartbeat_newer_than_known_is_a_stale_standby():
    st = grown(3)
    st.remote = Supabase(hb={"journal": {"id": "0123456789abcdef", "seq": 0}, "host": "old-mac"})
    assert "stale standby: another journal (01234567, host old-mac) ran the engine after this one last did (its " \
           "entry 0)" in refused(st)
    st.known_journals["0123456789abcdef"] = 5
    st.remote = Supabase(hb={"journal": {"id": "0123456789abcdef", "seq": 5}})
    assert st.verify_identity()["ok"] is True
    st.remote = Supabase(hb={"journal": {"id": "0123456789abcdef", "seq": 6}})
    assert "its entry 6" in refused(st)


@pytest.mark.parametrize("seq_off, id_off, bad", [(0, 0, False), (1, 0, True), (0, 1, True)])
def test_supabase_rows_of_this_journal_beyond_the_file_are_a_restored_backup(seq_off, id_off, bad):
    st = grown(3)
    lo = st.journal.id_base
    st.insert("trade", {"x": 1})  # entry 4, id lo + 1
    st.insert("fill", {"qty": 1}, returning=False)  # entry 5: the fill row Supabase holds (#1442)
    last, top = st.journal.last_seq(), st._max_id
    st.remote = Supabase({"fill": [{"id": 1, "jseq": lo + last + seq_off, "qty": 1}], "trade": [{"id": top + id_off}]})
    if not bad:
        assert st.verify_identity()["ok"] is True
        return
    msg = refused(st)
    assert (f"restored backup: Supabase holds rows of this journal up to entry {last + seq_off} / id "
            f"{top + id_off}, beyond the end of the file (entry {last}, id {top})") in msg


def test_another_journals_newest_row_is_a_stale_standby_until_it_is_known():
    st = grown(3)
    ep = st.journal.epoch % 1000 + 11
    st.remote = Supabase({"event": [{"id": 1, "jseq": ep * ID_SPAN + 0}], "fill": [{"id": 1, "jseq": ep * ID_SPAN}]})
    msg = refused(st)
    assert msg.count("stale standby") == 1  # one is enough
    assert f"the newest event row in Supabase comes from another journal (epoch {ep}, entry 0) this one has " \
           "never seen" in msg
    st.known_epochs[ep] = 0
    assert st.verify_identity()["ok"] is True


def test_adopting_skips_past_the_keys_supabase_holds_and_says_so(caplog):
    st = grown(3)
    run = st.insert("run", {"status": "running", "amount_usd": 100})
    lo, last = st.journal.id_base, st.journal.last_seq()
    ep = st.journal.epoch % 1000 + 11
    hb = {"journal": {"id": "feedfacecafebeef", "seq": 40}, "host": "old"}
    st.remote = Supabase({"fill": [{"id": 1, "jseq": lo + last + 20}], "order": [{"id": lo + 500}],
                          "event": [{"id": 2, "jseq": ep * ID_SPAN + 9}]}, hb=hb)
    with caplog.at_level(logging.WARNING, logger="kaibot.journal"):
        out = st.verify_identity(adopt=True)
    problems = out["adopted"]
    assert out["ok"] is True and len(problems) == 3 and out["heartbeat"]["id"] == "feedfacecafebeef"
    adopt = st.journal.last("adopt")[3]
    assert adopt == {"known": {"feedfacecafebeef": 40}, "epochs": {str(ep): 9, str(st.journal.epoch): last + 20},
                     "id_floor": lo + 500, "problems": problems, "skipped_to": last + 20}
    assert st.known_journals == {"feedfacecafebeef": 40} and st.known_epochs[ep] == 9
    ev = st.tables["event"][-1]
    assert ev["id"] == lo + 501  # ids go on past the highest Supabase holds
    assert ev["type"] == "journal_adopted" and ev["run_id"] == run["id"]
    assert ev["payload"] == {"journal": st.journal.journal_id, "problems": problems, "skipped_to": last + 20}
    assert st.journal.last_seq() > last + 20  # the next entries are past the keys Supabase holds
    assert caplog.messages == ["journal adopted with --adopt-journal: " + "; ".join(problems)]
    assert st.verify_identity()["ok"] is True  # adopted once: what it saw is now known


def test_adopting_a_journal_longer_than_what_supabase_holds_keeps_its_own_end():
    st = grown(5)
    st.remote = Supabase(hb={"journal": {"id": "other", "seq": 1}})
    out = st.verify_identity(adopt=True)
    assert st.journal.last("adopt")[3]["skipped_to"] == 5 and out["adopted"]
    ev = st.tables["event"][-1]
    assert ev["run_id"] is None and ev["payload"]["skipped_to"] == 5


# ------------------------------------------------------------------ bootstrap
RUN = {"id": 7, "status": "running", "kind": "paper"}


def supabase_with_a_run():
    return Supabase({
        "segment": [{"id": 2, "run_id": 7}, {"id": 1, "run_id": 7}, {"id": 3, "run_id": 8}],
        "trade": [{"id": 1, "run_id": 7}],
        "daily_result": [{"id": 1, "run_id": 7, "session": "s"}],
        "halt": [{"id": 4, "run_id": 7, "kind": "pause"}, {"id": 5, "run_id": 3, "kind": "multi_day_retired"},
                 {"id": 6, "run_id": 7, "kind": "multi_day_reenabled"}, {"id": 8, "run_id": 3, "kind": "pause"}],
        "gate_random": [{"id": 1, "run_id": 7}],
        "event": [{"id": 1, "run_id": 7, "type": "engine_start", "hash": "h1"},
                  {"id": 2, "run_id": 7, "type": "tick", "hash": "h2"}],
        "signal": [{"id": 10, "run_id": 7, "mode": "live"}, {"id": 11, "run_id": 7, "mode": "shadow"},
                   {"id": 12, "run_id": 7, "mode": "live"}],
        "gate_run": [{"id": 1, "signal_id": 10}, {"id": 2, "signal_id": 11}],
        "order": [{"id": 3, "signal_id": 12}, {"id": 4, "signal_id": 99}],
    }, run=dict(RUN))


def test_the_bootstrap_copies_the_active_run_and_records_what_it_saw():
    remote = supabase_with_a_run()
    st = store(remote)
    out = st.bootstrap()
    assert out == {"imported": 14, "run_id": 7}
    got = [(b["table"], b["row"]["id"]) for *_, b in st.journal.entries(kinds=("import",))]
    assert got == [("run", 7), ("segment", 1), ("segment", 2), ("trade", 1), ("daily_result", 1),
                   ("halt", 4), ("halt", 5), ("halt", 6), ("gate_random", 1), ("event", 1),
                   ("signal", 10), ("signal", 12), ("gate_run", 1), ("order", 3)]
    boot = st.journal.last("bootstrap")[3]
    assert boot == {"run_id": 7, "rows": 14, "prev_hash": "h2", "known": {}, "epochs": {}}
    assert st._prev_hash == "h2"  # #1112: Supabase's newest event, not the imported engine_start (h1)
    assert st.bootstrap() == {"imported": 0}  # once per journal
    assert st.journal.count(("bootstrap",)) == 1


def test_after_a_bootstrap_that_imported_events_the_chain_is_the_folds_and_a_snapshot_is_taken_1112():
    """#1112: the bootstrap imported engine_start (h1) and journalled Supabase's newest hash (h2); the store in
    memory goes on from h2, as a restart's fold of the same journal does, so snapshot() is not refused."""
    remote = supabase_with_a_run()
    st = store(remote)
    st.bootstrap()
    again = JournalStore(st.journal, supabase_with_a_run(), live=True)
    assert st._prev_hash == again._prev_hash == "h2"
    assert st.state() == again.state()
    st.snapshot("check")  # raised SnapshotMismatch (prev_hash) before the fix
    assert st.journal.count(("snapshot",)) == 1


def test_the_bootstrap_copies_the_gate_runs_of_the_live_signals_only():
    remote = supabase_with_a_run()
    remote.tables["gate_run"] = [{"id": 1, "signal_id": 10}, {"id": 2, "signal_id": 11}, {"id": 3, "signal_id": 12}]
    st = store(remote)
    st.bootstrap()
    assert [r["id"] for r in st.tables["gate_run"]] == [1, 3]
    assert [r["id"] for r in st.tables["signal"]] == [10, 12]
    assert ("signal", {"run_id": "eq.7", "mode": "eq.live", "order": "id.desc", "limit": "200"}) in remote.reads


def test_the_bootstrap_takes_the_newest_two_hundred_live_signals_oldest_first():
    remote = Supabase({"signal": [{"id": i, "run_id": 7, "mode": "live"} for i in range(1, 206)]}, run=dict(RUN))
    st = store(remote)
    st.bootstrap()
    ids = [r["id"] for r in st.tables["signal"]]
    assert ids == list(range(6, 206))


def test_a_bootstrap_without_an_active_run_copies_the_retirements_alone():
    remote = supabase_with_a_run()
    remote.run = None
    st = store(remote)
    assert st.bootstrap() == {"imported": 2, "run_id": None}
    assert [r["id"] for r in st.tables["halt"]] == [5, 6]
    assert st.journal.last("bootstrap")[3]["run_id"] is None


def test_a_bootstrap_without_events_keeps_no_hash_and_names_the_journals_it_saw():
    remote = Supabase({"fill": [{"id": 1, "jseq": 5 * ID_SPAN + 2}]}, hb={"journal": {"id": "old", "seq": 9}},
                      run=None)
    st = store(remote)
    st.bootstrap()
    boot = st.journal.last("bootstrap")[3]
    assert boot == {"run_id": None, "rows": 0, "prev_hash": None, "known": {"old": 9}, "epochs": {"5": 2}}
    assert st._prev_hash is None and st.known_journals == {"old": 9} and st.known_epochs == {5: 2}


def test_a_new_journal_with_supabase_unreadable_refuses_to_start():
    class Down(Supabase):
        def active_run(self):
            raise ConnectionError("no route to host")

    with pytest.raises(BootstrapError) as e:
        store(Down()).bootstrap()
    assert str(e.value) == ("The journal is new and Supabase cannot be read (no route to host). The engine needs "
                            "Supabase once, to copy the active run into the journal. Not starting.")


def test_without_supabase_there_is_nothing_to_copy():
    assert store(None).bootstrap() == {"imported": 0}
