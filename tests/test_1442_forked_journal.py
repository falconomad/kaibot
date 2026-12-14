"""#1442: a forked copy of the journal must not pass `verify_identity`.

Two-host seed 3 (#1215): the Mac's journal was copied to the VM while the Mac still ran, so two files carry one
journal id and epoch. The VM traded (an 11-share buy of B); the Mac, refused again and again (LeaseHeld, IdentityError),
appended a local `lease` record at every refused start. Its entry count grew past what Supabase held of the shared
journal id, so the start's checks, which compared entry NUMBERS only, passed: an engine with a flat ledger started
while the venue held B 11. Entry numbers alone cannot tell two forks of one journal apart; the start now also checks
that the entry Supabase last saw from this journal (the heartbeat's entry, the newest replicated row) is the entry
this file holds under that number.
"""

from __future__ import annotations

import shutil

import pytest
from test_journal import Remote
from test_journal_identity import fills, journal_with_run

from kaibot.engine.journal import IdentityError, Journal, JournalStore, Replicator


def _fork(tmp_path, remote, *, heartbeat: bool = True):
    """A runs; its file is copied to B (one journal id); A goes on trading and replicating; B, refused at every
    start, only appends local records until its entry count is past A's."""
    a, run, order = journal_with_run(tmp_path / "a.sqlite", remote)
    fills(a, order, 1)
    Replicator(a.journal, remote).pump()
    a.journal.close()
    shutil.copy(tmp_path / "a.sqlite", tmp_path / "b.sqlite")  # the copy, while A still runs
    a = JournalStore(Journal(tmp_path / "a.sqlite"), remote, live=True)
    a.verify_identity()
    fills(a, order, 4, px=30.0)  # A trades on after the copy
    if heartbeat:
        a.heartbeat("engine", {"state": "trading"})
    Replicator(a.journal, remote).pump()
    a_last = a.journal.last_seq()

    b = Journal(tmp_path / "b.sqlite")
    assert b.journal_id == a.journal.journal_id and b.epoch == a.journal.epoch, "one identity in two files"
    while b.last_seq() <= a_last + 5:  # B's refused starts: local lease records (never replicated)
        b.append("lease", {"state": "held_by_other", "holder": "H-b", "host": "b"})
    b.close()
    return a, run, order


def test_a_forked_copy_with_more_entries_refuses_to_start(tmp_path):
    remote = Remote()
    _fork(tmp_path, remote)
    b = JournalStore(Journal(tmp_path / "b.sqlite"), remote, live=True)
    with pytest.raises(IdentityError, match="forked copy"):
        b.verify_identity()


def test_a_forked_copy_refuses_to_start_on_the_rows_alone(tmp_path):
    """No heartbeat of A's reached Supabase (it was down for A's beats); its replicated rows still tell."""
    remote = Remote()
    _fork(tmp_path, remote, heartbeat=False)
    remote.tables.pop("heartbeat", None)
    b = JournalStore(Journal(tmp_path / "b.sqlite"), remote, live=True)
    with pytest.raises(IdentityError, match="forked copy"):
        b.verify_identity()


def test_a_forked_copy_may_be_adopted_on_purpose(tmp_path):
    remote = Remote()
    _fork(tmp_path, remote)
    b = JournalStore(Journal(tmp_path / "b.sqlite"), remote, live=True)
    out = b.verify_identity(adopt=True)
    assert any("forked copy" in p for p in out["adopted"])
    assert b.tables["event"][-1]["type"] == "journal_adopted"


def test_the_journal_that_ran_starts_again(tmp_path):
    """No false alarm: A itself (the file Supabase's rows and heartbeat came from) restarts, with or without the
    heartbeat, also after local records of its own."""
    remote = Remote()
    a, _, _ = _fork(tmp_path, remote)
    a.journal.append("lease", {"state": "released", "holder": "H-a", "host": "a"})
    a.journal.close()
    assert JournalStore(Journal(tmp_path / "a.sqlite"), remote, live=True).verify_identity()["ok"]
    remote.tables.pop("heartbeat")
    assert JournalStore(Journal(tmp_path / "a.sqlite"), remote, live=True).verify_identity()["ok"]


def test_a_heartbeat_without_a_checksum_is_judged_as_before(tmp_path):
    """A heartbeat written by an older release names no checksum: only its entry number is compared."""
    remote = Remote()
    a, _, _ = journal_with_run(tmp_path / "a.sqlite", remote)
    a.heartbeat("engine", {"state": "trading"})
    Replicator(a.journal, remote).pump()
    hb = remote.tables["heartbeat"][0]
    hb["detail"] = {**hb["detail"], "journal": {k: v for k, v in hb["detail"]["journal"].items() if k != "sum"}}
    a.journal.close()
    assert JournalStore(Journal(tmp_path / "a.sqlite"), remote, live=True).verify_identity()["ok"]


def test_an_adopted_fork_starts_until_the_other_file_runs_again(tmp_path):
    """The owner's `--adopt-journal` accepts what it saw (heartbeat and rows); a new heartbeat or row of the other
    file afterwards is judged again."""
    remote = Remote()
    a, _, order = _fork(tmp_path, remote)
    b = JournalStore(Journal(tmp_path / "b.sqlite"), remote, live=True)
    b.verify_identity(adopt=True)
    b.journal.close()
    assert JournalStore(Journal(tmp_path / "b.sqlite"), remote, live=True).verify_identity()["ok"]
    fills(a, order, 1, px=40.0)
    Replicator(a.journal, remote).pump()  # A's next row reaches Supabase
    with pytest.raises(IdentityError, match="forked copy"):
        JournalStore(Journal(tmp_path / "b.sqlite"), remote, live=True).verify_identity()
