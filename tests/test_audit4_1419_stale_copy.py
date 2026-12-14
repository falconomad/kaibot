"""#1419 (found by the #1215 two-host seeds): a standby host whose journal is a COPY of the running host's (the
cut-over runbook copies the data folder: same journal id, same epoch) grows its own journal at every refused start
(the lease's `held_by_other` record). `verify_identity` compared entry numbers of that one journal id only, so once
the stale copy had more entries than the running host's last heartbeat named, it passed as the newest journal and
started on old state when it next got the lease. Now the heartbeat also carries the checksum of the entry it names
(the journal's hash chain), and a journal whose own entry at that number differs is a forked copy: refused (exit 4)
unless adopted. Written before the fix."""

from __future__ import annotations

import contextlib
import sqlite3

import pytest
from test_journal import Remote
from test_journal_identity import fills, journal_with_run

from kaibot.engine.journal import IdentityError, Journal, JournalStore, Replicator


def _copy(src, dst) -> None:
    """The runbook's copy of the data folder's journal (sqlite's online backup, as the DST world does)."""
    with contextlib.closing(sqlite3.connect(src)) as a, contextlib.closing(sqlite3.connect(dst)) as b:
        a.backup(b)


def _refused_starts(st: JournalStore, n: int) -> None:
    """What a start refused with LeaseHeld leaves in the journal (engine/lease.py `_record`)."""
    for _ in range(n):
        st.journal.append("lease", {"state": "held_by_other", "holder": "H-vm", "host": "vm", "machine": "m"})


def _forked(tmp_path):
    """The Mac runs; its journal is copied to the VM; the Mac goes on (more entries, a heartbeat); the VM's copy is
    refused again and again until it has more entries than the Mac's last heartbeat names."""
    remote = Remote()
    mac, run, order = journal_with_run(tmp_path / "mac.sqlite", remote)
    fills(mac, order, 2)
    mac.heartbeat("engine", {"state": "trading"})
    Replicator(mac.journal, remote).pump()
    _copy(tmp_path / "mac.sqlite", tmp_path / "vm.sqlite")
    fills(mac, order, 3)
    mac.heartbeat("engine", {"state": "trading"})
    Replicator(mac.journal, remote).pump()
    vm = JournalStore(Journal(tmp_path / "vm.sqlite"), remote, live=True)
    assert vm.journal.journal_id == mac.journal.journal_id and vm.journal.epoch == mac.journal.epoch
    _refused_starts(vm, mac.journal.last_seq() - vm.journal.last_seq() + 5)
    assert vm.journal.last_seq() > mac.journal.last_seq()
    return remote, mac, vm, order


def test_a_copied_journal_grown_past_the_running_one_is_refused(tmp_path):
    remote, mac, vm, _ = _forked(tmp_path)
    assert vm.bootstrap() == {"imported": 0}
    with pytest.raises(IdentityError, match="copy"):
        vm.verify_identity()


def test_the_running_journal_itself_still_starts(tmp_path):
    """The Mac restarts on its own journal (entries appended after its last heartbeat): it is the newest."""
    remote, mac, vm, order = _forked(tmp_path)
    fills(mac, order, 2)  # after the heartbeat, before the restart
    mac.journal.close()
    again = JournalStore(Journal(tmp_path / "mac.sqlite"), remote, live=True)
    assert again.verify_identity()["ok"]


def test_the_copy_starts_when_the_running_host_stopped_at_the_copy(tmp_path):
    """The runbook's clean cut-over: the Mac stops, its journal is copied, the VM starts on the copy (its entries
    after the copy are its own; the Mac's last heartbeat names an entry both journals share)."""
    remote = Remote()
    mac, run, order = journal_with_run(tmp_path / "mac.sqlite", remote)
    fills(mac, order, 2)
    mac.heartbeat("engine", {"state": "stopped"})
    Replicator(mac.journal, remote).pump()
    mac.journal.close()
    _copy(tmp_path / "mac.sqlite", tmp_path / "vm.sqlite")
    vm = JournalStore(Journal(tmp_path / "vm.sqlite"), remote, live=True)
    _refused_starts(vm, 3)
    assert vm.verify_identity()["ok"]
    vm.heartbeat("engine", {"state": "trading"})
    fills(vm, order, 1)
    assert JournalStore(Journal(tmp_path / "vm.sqlite"), remote, live=True).verify_identity()["ok"]
    # and the Mac's old journal is now the stale one
    with pytest.raises(IdentityError):
        JournalStore(Journal(tmp_path / "mac.sqlite"), remote, live=True).verify_identity()


def test_a_heartbeat_without_a_checksum_is_checked_by_its_number_as_before(tmp_path):
    """A heartbeat written before this release names no checksum: the heartbeat is checked by its entry number alone,
    as before, and says nothing of a fork. #1442 (main, lane engine3) still finds this fork by the newest replicated
    row of the journal's range, which is not this file's entry under that number."""
    remote, mac, vm, _ = _forked(tmp_path)
    for row in remote.tables["heartbeat"]:
        row["detail"]["journal"].pop("sum", None)
    with pytest.raises(IdentityError, match="forked copy") as e:
        vm.verify_identity()
    assert "last heartbeat" not in str(e.value) and "row of entry" in str(e.value)


def test_a_forked_copy_adopted_by_the_owner_starts_until_the_other_copy_runs_again(tmp_path):
    remote, mac, vm, order = _forked(tmp_path)
    out = vm.verify_identity(adopt=True)
    assert out["adopted"] and any("copy" in p for p in out["adopted"])
    assert JournalStore(Journal(tmp_path / "vm.sqlite"), remote, live=True).verify_identity()["ok"]
    fills(mac, order, 1)
    mac.heartbeat("engine", {"state": "trading"})  # the other copy beats again: the VM's is stale again
    with pytest.raises(IdentityError, match="copy"):
        JournalStore(Journal(tmp_path / "vm.sqlite"), remote, live=True).verify_identity()


def test_the_heartbeat_names_the_checksum_of_its_entry(tmp_path):
    remote = Remote()
    st, _, _ = journal_with_run(tmp_path / "j.sqlite", remote)
    st.heartbeat("engine", {"state": "trading"})
    j = remote.tables["heartbeat"][-1]["detail"]["journal"]
    (last,) = st.journal.db.execute("select sum from entry where seq = ?", (j["seq"],)).fetchone()
    assert j["sum"] == last and j["id"] == st.journal.journal_id
