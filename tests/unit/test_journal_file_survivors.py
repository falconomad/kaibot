"""#546 (weekly mutation testing), sixth pass on `engine/journal.py` (8 Dec 2026): the journal file itself.

Written for the survivors of the branch trial of 8 Dec 2026 (journal: 482 of 2,956):

- `Journal.__init__`: a path in folders that do not exist yet, the identity (epoch never 0), its creation time;
- `entry_has_sums`: the files that are not a journal, and what the refusal says;
- `append`: the text an entry is stored as (sorted keys, datetimes in UTC);
- the read cache (`_cached`, `_unchanged`): which kinds are kept, from which read, dropped when another
  connection writes; `entries` across cached kinds, with `after` and `limit`; `stream` in chunks;
- `check_structure`, `_assert_durable`, `_check` / `_checked` (the first damage kept), `entry_sum`,
  `check_entry`, `_json`, `select_rows`, `_same`.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import os
import sqlite3
import time
import uuid
from datetime import UTC, datetime

import pytest

from kaibot.engine import journal as J
from kaibot.engine.journal import DurabilityError, Journal, JournalCorrupt

T0 = datetime(2026, 8, 3, 15, 0, tzinfo=UTC)


@pytest.fixture
def new_york(monkeypatch):
    """The process's local time zone is New York (the Mac's), not UTC: a time that must be UTC shows it."""
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    yield
    monkeypatch.undo()
    time.tzset()


# ---------------------------------------------------------------- the file and its identity


def test_a_journal_in_folders_that_do_not_exist_yet_creates_them(tmp_path):
    p = tmp_path / "a" / "b" / "journal.sqlite"
    j = Journal(p)
    assert p.exists() and j.append("note", {}) == 1


@pytest.mark.parametrize(("n", "epoch"), [(0, 1), (J.EPOCHS - 1, J.EPOCHS), (J.EPOCHS, 1)])
def test_the_epoch_is_never_zero(monkeypatch, n, epoch):
    monkeypatch.setattr(J.uuid, "uuid4", lambda: uuid.UUID(int=n))
    j = Journal(":memory:")
    assert j.epoch == epoch and j.id_base == epoch * J.ID_SPAN


def test_the_creation_time_is_written_in_utc(new_york):
    j = Journal(":memory:", now=lambda: T0)
    assert j.meta("created") == "2026-08-03T15:00:00+00:00"


def test_entry_times_and_datetimes_in_bodies_are_utc_and_keys_sorted(new_york):
    j = Journal(":memory:", now=lambda: T0)
    j.append("note", {"b": T0, "a": 1})
    ts, body = j.db.execute("select ts, body from entry").fetchone()
    assert ts == "2026-08-03T15:00:00+00:00"
    assert body == '{"a":1,"b":"2026-08-03T15:00:00+00:00"}'
    assert J._json(T0) == "2026-08-03T15:00:00+00:00"


# ---------------------------------------------------------------- files that are not a journal (#770)


def make_file(path, sql):
    db = sqlite3.connect(path)
    db.executescript(sql)
    db.commit()
    db.close()


def test_an_identity_without_an_entry_table_is_refused(tmp_path):
    p = tmp_path / "j.sqlite"
    make_file(p, "create table meta (k text primary key, v text); insert into meta values ('journal_id', 'abc');")
    with pytest.raises(JournalCorrupt) as e:
        Journal(p)
    assert str(e.value) == ("the journal file is damaged: it has an identity and no entry table. Not folded. "
                            "See docs/ops/ledger.md, 'Checksums'.")


def test_an_entry_table_of_other_columns_is_refused_and_named(tmp_path):
    p = tmp_path / "j.sqlite"
    cols = ", ".join(f"column_number_{i} text" for i in range(12))
    make_file(p, f"create table entry (seq integer primary key, {cols});")
    with pytest.raises(JournalCorrupt) as e:
        Journal(p)
    named = ", ".join(["seq INTEGER"] + [f"column_number_{i} TEXT" for i in range(12)])[:200]
    assert str(e.value) == ("the journal file is damaged: its entry table is not the journal's (columns " + named
                            + "). Not folded. See docs/ops/ledger.md, 'Checksums'.")


def test_a_file_that_recorded_its_cut_over_and_lost_its_checksums_says_so(tmp_path):
    p = tmp_path / "j.sqlite"
    make_file(p, "create table entry (seq integer primary key autoincrement, ts text not null, kind text not null, "
                 "body text not null); create table meta (k text primary key, v text); "
                 "insert into meta values ('checksum_from', '1');")
    with pytest.raises(JournalCorrupt) as e:
        Journal(p)
    assert str(e.value).endswith("body TEXT; it recorded a checksum cut-over, so its entries had checksums). Not "
                                 "folded. See docs/ops/ledger.md, 'Checksums'.")


# ---------------------------------------------------------------- the read cache (M10 1.24)


def test_a_kind_is_kept_from_its_second_read_and_bulk_kinds_never():
    j = Journal(":memory:")
    for k in ("note", "row", "note"):
        j.append(k, {"k": k})
    j.entries(kinds=("note",))
    j.entries(kinds=("row",))
    assert "note" not in j._cache  # a first read is not worth keeping
    j.entries(kinds=("note",))
    j.entries(kinds=("row",))
    kept = j._cache.get("note")
    assert isinstance(kept, J._Kind) and "row" not in j._cache
    j.append("note", {"k": "more"})
    assert [b["k"] for _, _, _, b in j.entries(kinds=("note",))] == ["note", "note", "more"]
    assert j._cache["note"] is kept  # kept and extended, not read again


def test_a_write_by_another_connection_drops_the_cache(tmp_path):
    p = tmp_path / "j.sqlite"
    j = Journal(p)
    j.append("note", {"n": 1})
    j.entries(kinds=("note",))
    j.entries(kinds=("note",))
    other = Journal(p)
    other.append("note", {"n": 2})
    assert [b["n"] for _, _, _, b in j.entries(kinds=("note",))] == [1, 2]


def test_cached_reads_of_two_kinds_come_in_journal_order_after_and_up_to_the_limit():
    j = Journal(":memory:", now=lambda: T0)  # every entry the same time: only the numbers order them
    for i in range(6):
        j.append("a" if i % 2 == 0 else "b", {"i": i})
    for _ in range(2):
        j.entries(kinds=("a",))
        j.entries(kinds=("b",))
    assert [e[0] for e in j.entries(kinds=("a", "b"))] == [1, 2, 3, 4, 5, 6]
    assert [e[0] for e in j.entries(after=1, kinds=("a",))] == [3, 5]
    assert [e[0] for e in j.entries(kinds=("a", "b"), limit=4)] == [1, 2, 3, 4]


def test_stream_reads_every_entry_once_in_chunks():
    j = Journal(":memory:")
    for i in range(4):
        j.append("row", {"i": i})
    assert [e[0] for e in itertools.islice(j.stream(chunk=2), 10)] == [1, 2, 3, 4]
    j.append("row", {"i": 4})
    assert [e[0] for e in itertools.islice(j.stream(chunk=2), 10)] == [1, 2, 3, 4, 5]


# ---------------------------------------------------------------- damage and durability


class Rows:
    """A connection whose integrity check answers `rows` (or raises `error`); every other statement is real."""

    def __init__(self, db, rows=None, error=None):
        self.db, self.rows, self.error = db, rows, error

    def execute(self, sql, *a):
        if sql == "pragma integrity_check":
            if self.error:
                raise self.error

            class R:
                rows = self.rows

                def fetchall(self):
                    return [(r,) for r in self.rows]
            return R()
        return self.db.execute(sql, *a)


def test_a_damaged_file_is_named_by_its_first_three_findings_in_300_characters():
    j = Journal(":memory:")
    found = [f"row {i} missing from index entry_kind_seq " + "w" * 90 for i in range(4)]
    j.db = Rows(j.db, rows=found)
    with pytest.raises(JournalCorrupt) as e:
        j.check_structure()
    assert str(e.value) == ("the journal file is damaged (" + "; ".join(found[:3])[:300]
                            + "): see docs/ops/ledger.md, Checksums")


def test_only_the_first_three_findings_are_named():
    j = Journal(":memory:")
    j.db = Rows(j.db, rows=["a", "b", "c", "d"])
    with pytest.raises(JournalCorrupt) as e:
        j.check_structure()
    assert str(e.value) == "the journal file is damaged (a; b; c): see docs/ops/ledger.md, Checksums"


def test_a_file_sqlite_cannot_read_is_named():
    j = Journal(":memory:")
    j.db = Rows(j.db, error=sqlite3.DatabaseError("file is not a database"))
    with pytest.raises(JournalCorrupt, match=r"^the journal file cannot be read: file is not a database$"):
        j.check_structure()


def test_on_macos_both_fullfsync_settings_are_required(monkeypatch, tmp_path):
    monkeypatch.setattr(J.sys, "platform", "darwin")
    monkeypatch.setattr(Journal, "durability", lambda self: {"journal_mode": "wal", "synchronous": 2, "fullfsync": 0,
                                                             "checkpoint_fullfsync": 0})
    p = tmp_path / "j.sqlite"
    with pytest.raises(DurabilityError) as e:
        Journal(p)
    assert str(e.value) == (f"The journal {p} is not durable: checkpoint_fullfsync is 0, must be 1, fullfsync is 0, "
                            "must be 1. An entry could "
                            "be lost in a crash or a power cut after the engine acted on it. Not starting "
                            "(docs/ops/ledger.md, 'Durability').")


def test_the_first_damage_found_is_kept(tmp_path):
    p = tmp_path / "j.sqlite"
    j = Journal(p)
    for i in range(3):
        j.append("note", {"i": i})
    j.db.execute("drop trigger entry_no_update")  # a damaged disk, as tests/test_journal_snapshot.py makes one
    j.db.execute("update entry set body = '{\"i\":9}' where seq = 2")
    with pytest.raises(JournalCorrupt) as first:
        j.entries()
    assert j.damage is first.value
    j.db.execute("update entry set body = '{\"i\":8}' where seq = 1")
    with pytest.raises(JournalCorrupt):
        j.verify()
    assert j.damage is first.value


def test_verify_keeps_the_damage_it_finds(tmp_path):
    j = Journal(tmp_path / "j.sqlite")
    j.append("note", {})
    j.db.execute("drop trigger entry_no_update")
    j.db.execute("update entry set kind = 'other'")
    with pytest.raises(JournalCorrupt) as e:
        j.verify()
    assert j.damage is e.value


# ---------------------------------------------------------------- pure helpers


def test_the_first_entrys_checksum_chains_to_nothing():
    assert J.entry_sum(None, 1, "t", "k", "{}") == hashlib.sha256(b"|1|t|k|{}").hexdigest()


def test_an_entry_at_the_cut_over_must_carry_a_checksum():
    with pytest.raises(JournalCorrupt, match="journal entry 5 has no checksum"):
        J.check_entry(None, 5, "t", "k", "{}", None, 5)
    J.check_entry(None, 4, "t", "k", "{}", None, 5)  # before it: accepted as written


def test_select_rows_reads_in_lists_and_unknown_operators_as_written():
    rows = [{"s": "XA"}, {"s": "B"}, {"s": None}, {"s": "null"}]
    assert J.select_rows(rows, {"s": "in.(XA,B)"}) == [{"s": "XA"}, {"s": "B"}]
    assert J.select_rows(rows, {"s": "in.null"}) == [{"s": "null"}]


def test_floats_match_up_to_the_tolerance_itself():
    assert J._same(0.0, 0.0050000000050000005)  # exactly 0.005 + 1e-9 * 0.005 apart: still the same


def test_json_of_a_datetime_is_utc_whatever_the_local_zone(new_york):
    assert json.dumps(datetime(2026, 1, 2, 15, 0, tzinfo=UTC), default=J._json) == '"2026-01-02T15:00:00+00:00"'
    assert os.environ["TZ"] == "America/New_York"


def test_find_keeps_the_kind_from_its_first_look_and_reads_only_that_kind():
    j = Journal(":memory:")
    j.append("md_decision", {"strategy": "t", "session": "d1"})
    j.append("row", {"strategy": "t", "session": "d1"})  # another kind with the same fields
    j.append("md_decision", {"strategy": "u", "session": "d1"})
    assert j.find("md_decision", strategy="t", session="d1") == [{"strategy": "t", "session": "d1"}]
    assert isinstance(j._cache.get("md_decision"), J._Kind)  # an indexed kind is worth keeping at once
    assert j.find("row", strategy="t") == [{"strategy": "t", "session": "d1"}]  # a bulk kind: the plain read


def test_a_snapshots_digest_is_the_sha256_of_its_compact_sorted_json():
    assert J.state_digest({"b": [1, 2], "a": {"c": 1}}) == hashlib.sha256(b'{"a":{"c":1},"b":[1,2]}').hexdigest()
