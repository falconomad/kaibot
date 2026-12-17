"""Audit 6, E26-9 (#1591). Written before the fix.

The replicator's thread pumped every 2 s whatever the lease: an engine that woke from a pause after another journal
had taken over sent its backlog of `update` and natural-key `upsert` rows (run status, daily_result, ...) before it
found the lease lost, and its stop after a lost lease flushed them too. They overwrote the new engine's rows in
Supabase. Now rows go out only while the lease is proved; once it is lost, only inserts."""

from __future__ import annotations

from test_journal import Remote

from kaibot.engine.journal import Journal, JournalStore, Replicator


class _Lease:
    def __init__(self):
        self.ok, self.lost = True, False


def _setup():
    remote = Remote()
    st = JournalStore(Journal(), remote, live=True)
    rep = Replicator(st.journal, remote)
    rep.lease = _Lease()
    run = st.insert("run", {"amount_usd": 5000, "status": "running", "level": "balanced"})
    assert rep.pump() == 1
    return remote, st, rep, run


def test_E26_9_nothing_is_sent_while_the_lease_is_not_proved():
    remote, st, rep, run = _setup()
    rep.lease.ok = False  # the Mac woke from sleep: the lease is older than its TTL until a renewal proves it
    st.update("run", {"id": run["id"]}, {"status": "paused"})
    assert rep.pump() == 0 and rep.pending() == 1 and remote.tables["run"][0]["status"] == "running"
    rep.lease.ok = True  # renewed: ours after all, the row goes out
    assert rep.pump() == 1 and remote.tables["run"][0]["status"] == "paused"


def test_E26_9_after_a_lost_lease_only_inserts_go_out():
    remote, st, rep, run = _setup()
    rep.lease.ok, rep.lease.lost = False, True
    st.update("run", {"id": run["id"]}, {"status": "paused"})  # would overwrite the new engine's run row
    st.upsert("daily_result", {"run_id": run["id"], "session": "2026-12-16", "pnl_venue": 1.0, "pnl_shadow": 1.0},
              "run_id,session")
    st.event("engine_stop", {"positions": []}, run["id"])  # this journal's own row
    rep.pump()
    assert remote.tables["run"][0]["status"] == "running" and not remote.tables.get("daily_result")
    assert [e["type"] for e in remote.tables["event"]] == ["engine_stop"]
    assert rep.pending() == 0 and rep.skipped_after_lost == 2  # skipped, never sent later


def test_E26_9_without_a_lease_every_row_goes_out_as_before():
    remote = Remote()
    st = JournalStore(Journal(), remote, live=True)
    rep = Replicator(st.journal, remote)
    run = st.insert("run", {"amount_usd": 5000, "status": "running", "level": "balanced"})
    st.update("run", {"id": run["id"]}, {"status": "paused"})
    assert rep.pump() == 2 and remote.tables["run"][0]["status"] == "paused"
