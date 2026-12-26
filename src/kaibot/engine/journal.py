"""The local journal (S77, #117; decision 15: "local journal first, Supabase asynchronously"; audit D5, H2).

One SQLite file (`data/live/journal.sqlite` for the paper engine) with one append-only table. Everything the engine
records goes into it first and is durable (WAL, synchronous=FULL, `fullfsync` on macOS; read back when the file is
opened, and a journal without them is refused: M9 1.18) before the call that follows it returns:

- `row` entries: every write the engine used to send to Supabase (insert, update, upsert), in order;
- ledger entries (engine/ledger.py: run, fill, mark, dividend, split, position): the accounting;
- `intent` / `ack` entries: every broker call, written BEFORE the call and answered after it;
- `import` / `bootstrap`: rows copied from Supabase the first time a journal is started on an existing run.

Every entry carries a checksum over its number, time, kind and text, chained to the entry before it (#496). It is
checked when the file is opened and on every read; an entry that fails is never folded (JournalCorrupt names it).

State is a fold over it: `JournalStore` materialises the engine's tables from the `row` and `import` entries when it
opens, and the engine folds the ledger from the ledger entries. A restart reads the file and is where it was.

Supabase is a replica. `Replicator` sends the `row` entries in journal order, from a cursor, on its own thread; an
outage only makes the replica late. Every send is idempotent (engine-assigned ids for the four tables other rows
point to, a `jseq` column with the journal sequence number elsewhere, natural keys for the rest), so a retry after
an unknown outcome and a full `rebuild()` never duplicate a row. A "duplicate key" answer is checked against the
stored row: the same row is done; another row is a conflict, recorded and reported, and replication goes on.
A row Supabase refuses for what it is (a constraint, a column it does not have), again and again, is poison: it is
journalled (`replica_poison`), reported and skipped, and the rows behind it go out (M9 1.12).
Migration 0018 makes the ids and `jseq` acceptable to the database.

Every journal has an identity (a uuid and an epoch, in its `meta` table); its ids and `jseq` values live in its own
range (`epoch << 32`), so two journals never share a key. At every start `JournalStore.verify_identity` refuses a
journal that is not the newest one Supabase has seen (a stale standby, a restored backup) unless adopted
(`--adopt-journal`; docs/ops/ledger.md, "Taking over").

Before 0018 is applied the replica degrades instead of stopping (the dashboard keeps updating): the replicator
looks once, at its first contact with Supabase, for `ledger_day` and `segment.jseq`. Without them it writes the
pre-0018 tables the way the engine always did: the database assigns the ids of run / signal / order / trade (the
journal keeps a map from the engine's id to the database's and translates every reference), no `jseq`, and the
ledger's own tables stay in the journal. A send whose answer was lost may then be duplicated on retry, as before
S77: every table without a natural key, so run, signal, trade, fill, event, halt, segment, gate_run and
gate_report (a doubled trade or fill count on the dashboard, a duplicate in the event hash chain; decisions are not
affected, the engine's state is local). This goes away once 0018 is applied (#165). `rebuild()` is refused.
Apply 0018 and restart the engine to switch; references to rows sent before the switch still go through the map.

Reads of the engine's own tables are answered locally. Only tables other writers own (the dashboard's commands
and configs, the trial registry, the news desk) are read from Supabase, with a short timeout and a breaker.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import logging
import marshal
import re
import sqlite3
import sys
import threading
import time
import uuid
from bisect import bisect_right
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from kaibot.engine import event_names
from kaibot.engine.store import read_all

log = logging.getLogger("kaibot.journal")

# Tables only the engine writes: answered from the journal. Everything else is read from (and written to) Supabase.
LOCAL_TABLES = frozenset({"run", "segment", "signal", "gate_run", "order", "fill", "trade", "ledger", "daily_result",
                          "halt", "event", "gate_random", "gate_report", "room_session", "ledger_day",
                          "ledger_position"})
ID_TABLES = frozenset({"run", "signal", "order", "trade"})  # other rows point at these: replicated with our id
JSEQ_TABLES = frozenset({"segment", "gate_run", "fill", "halt", "event", "gate_report"})  # deduplicated on jseq
# R2-ENGINE-1: the run's rows a new journal copies, and the columns that name one row of a run (the read's order)
RUN_TABLES = {"segment": ("id",), "trade": ("id",), "daily_result": ("session",), "halt": ("id",),
              "gate_random": ("session", "strategy")}
DEFAULT_TS = {"halt": "ts", "gate_report": "ts", "gate_random": "created_at"}  # set when written, not replicated
LIVE_ID_BASE = 1_000_000_000  # every engine-assigned id is above this (the database's own sequences stay below)
# Journal identity (B1 of the #117 review): every journal file has a uuid and an epoch drawn from it. Its ids and its
# `jseq` values are `epoch << 32 | n`, so two journals (a standby, a recreated volume, a new machine) never share a
# key in Supabase. Epochs stay below 2**21 so every key is below 2**53 (exact in JavaScript, i.e. the dashboard).
ID_SPAN = 1 << 32
EPOCHS = (1 << 21) - 1
LEDGER_TABLES = frozenset({"ledger_day", "ledger_position"})  # created by 0018: not replicated before it
FK_COLUMNS = {"run_id": "run", "signal_id": "signal", "order_id": "order", "trade_id": "trade"}
SCHEMA_0018, SCHEMA_PRE_0018 = "0018", "pre-0018"
MULTI_DAY_RETRY_S = 3600.0  # #384: how often a missing `ledger.multi_day` column is tried again
# M9 1.12 (#437, audit D1): a row Supabase answers with a refusal of the row itself (HTTP 4xx, see `_refusal`) on
# POISON_AFTER_N passes spread over at least POISON_AFTER_S is poison: journalled, reported, skipped. Both, so a
# passing state (PostgREST reloading its schema right after a migration) is waited out, not skipped.
POISON_AFTER_N, POISON_AFTER_S = 5, 120.0
POISON_REALARM_S = 3600.0  # QA-Ops (#516): a cause still skipping rows is announced again this long after its alarm
BACKLOG_ALARM_S = 600.0  # rows waiting, and not fewer at any look, for this long: an alarm

# M10 1.24 (#449): the kinds never kept in the journal's read cache (`Journal._cache`): the engine's table rows are
# the bulk of the file (390 minute rows a session), are folded once at start and sent by the replicator in batches
BULK_KINDS = frozenset({"row", "import", "snapshot"})
# ... and the tables whose rows the LIVE store does not keep in memory (`live_store`): one row a minute, written for
# Supabase and the dashboard, never read back by the engine. The journal keeps every one of them.
MINUTE_TABLES = frozenset({"ledger"})
SNAPSHOT_V = 1

SCHEMA = """
create table if not exists entry (
  seq  integer primary key autoincrement,
  ts   text not null,
  kind text not null,
  body text not null,
  sum  text
);
create trigger if not exists entry_no_update before update on entry
  begin select raise(abort, 'the journal is append-only'); end;
create trigger if not exists entry_no_delete before delete on entry
  begin select raise(abort, 'the journal is append-only'); end;
create table if not exists cursor (name text primary key, seq integer not null);
create table if not exists meta (k text primary key, v text not null);
create table if not exists idmap (name text not null, tbl text not null, engine_id integer not null,
  db_id integer not null, primary key (name, tbl, engine_id));
-- #244: the kind reads (`entries(kinds=...)`, `count`) use this instead of scanning every entry. Added to an older
-- file when it is opened: idempotent, and SQLite builds it in one transaction (a crash leaves none half-built).
-- No row, trigger, identity or cursor changes.
create index if not exists entry_kind_seq on entry (kind, seq);
"""


def entry_sum(prev: str | None, seq: int, ts: str, kind: str, body: str) -> str:
    """#496: an entry's checksum, chained to the checksum of the entry before it ("" when that one has none)."""
    return hashlib.sha256(f"{prev or ''}|{seq}|{ts}|{kind}|{body}".encode()).hexdigest()


def check_entry(prev: str | None, seq: int, ts: str, kind: str, body: str, sum_: str | None, sum_from: int) -> None:
    """Raise JournalCorrupt unless the entry is what was appended. An entry without a checksum is accepted only
    below the recorded cut-over (`meta.checksum_from`: what an older journal held when checksums began)."""
    if sum_ is None:
        if seq >= sum_from:
            raise JournalCorrupt(
                f"journal entry {seq} has no checksum (every entry from {sum_from} on must carry one): written by "
                "an older release or damaged. Not folded. See docs/ops/ledger.md, 'Checksums'.")
        return
    if entry_sum(prev, seq, ts, kind, body) != sum_:
        raise JournalCorrupt(
            f"journal entry {seq} fails its checksum: it was changed after it was written, or the entry before it "
            "was changed or is missing (a damaged disk or a bad copy). Not folded. See docs/ops/ledger.md, "
            "'Checksums'.")


# #770: the `entry` table as `pragma table_info` gives it (name, declared type, not null, primary key): what SCHEMA
# creates, and what a journal from before the checksums (#496) has (the same without `sum`). Nothing else is a journal
ENTRY_COLUMNS = (("seq", "INTEGER", 0, 1), ("ts", "TEXT", 1, 0), ("kind", "TEXT", 1, 0), ("body", "TEXT", 1, 0),
                 ("sum", "TEXT", 0, 0))


def entry_has_sums(db: sqlite3.Connection) -> bool:
    """#770: True for a journal whose entries carry checksums, False for one from before them; JournalCorrupt for
    any other `entry` table. A damaged byte in the file's schema (`sqlite_master`) can rename the `sum` column
    (`body text not null,\\n  sum  text` read as a column `U` of type `sum  text`); taken for an older file, the
    journal added a new, empty `sum` column and moved the cut-over past every entry: all of them were then accepted
    without their checksums. A file that already recorded its cut-over (`meta.checksum_from`) had checksums, so
    it is refused too when they are gone. Read-only: nothing is written to a file that is refused."""
    try:
        cols = tuple((str(r[1]), str(r[2]).upper(), int(r[3]), int(r[5]))
                     for r in db.execute("pragma table_info(entry)"))
        if cols == ENTRY_COLUMNS:
            return True
        cut = ident = None
        if db.execute("select 1 from sqlite_master where type = 'table' and name = 'meta'").fetchone():
            cut = db.execute("select v from meta where k = 'checksum_from'").fetchone()
            ident = db.execute("select v from meta where k = 'journal_id'").fetchone()
    except sqlite3.DatabaseError as e:
        raise JournalCorrupt(f"the journal file cannot be read: {e}") from e
    if not cols and cut is None and ident is None:
        return True  # a new file: SCHEMA creates the table with its checksums
    if cols == ENTRY_COLUMNS[:4] and cut is None:
        return False
    if not cols:  # a journal whose entry table is gone (a damaged name): never started again as an empty one
        raise JournalCorrupt("the journal file is damaged: it has an identity and no entry table. Not folded. "
                             "See docs/ops/ledger.md, 'Checksums'.")
    raise JournalCorrupt(
        "the journal file is damaged: its entry table is not the journal's (columns "
        + ", ".join(f"{n} {t}" for n, t, _, _ in cols)[:200]
        + ("; it recorded a checksum cut-over, so its entries had checksums" if cut is not None else "")
        + "). Not folded. See docs/ops/ledger.md, 'Checksums'.")


# an entry with its checksum and the checksum of the entry before it (None: the first one)
SUM_COLUMNS = ("seq, ts, kind, body, sum, "
               "(select p.sum from entry p where p.seq < entry.seq order by p.seq desc limit 1)")


def _json(o):
    if isinstance(o, datetime):
        return o.astimezone(UTC).isoformat()
    if isinstance(o, date):
        return o.isoformat()
    if hasattr(o, "item"):  # numpy scalars
        return o.item()
    raise TypeError(type(o))


def engine_chain_tip(remote) -> str | None:
    """E36-8 (#1592): the hash of the engine's newest event in Supabase (writer null; every other writer names
    itself, migration 0097), where a new journal's chain goes on. Before 0097: the newest event, as before."""
    try:
        last = remote.select("event", {"select": "hash", "writer": "is.null", "order": "id.desc", "limit": "1"})
    except Exception as e:
        if "writer" not in str(e):
            raise
        last = remote.select("event", {"select": "hash", "order": "id.desc", "limit": "1"})
    return last[0]["hash"] if last else None


def canon(x):
    """What the row looks like after a trip through JSON (and through Supabase): datetimes as ISO text."""
    return json.loads(json.dumps(x, default=_json))


class Journal:
    def __init__(self, path: str | Path = ":memory:", now: Callable[[], datetime] = lambda: datetime.now(UTC),
                 verify: bool = True):
        """`verify`: check every entry's checksum now (#496); False only for `reseal` (the command line)."""
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.now = now
        self.lock = threading.RLock()
        # #551: the first damage a read found. A broad handler on the tick path may catch the JournalCorrupt it
        # raised; the engine raises this one again (Engine._journal_intact). Set only by `_check` / `_checked`
        self.damage: JournalCorrupt | None = None
        # M10 1.24 (#449): what `entries(kinds=...)` returned for a kind, kept and extended on append, so a tick's
        # many reads of the same small kinds do not scan and parse the file again (`_cached`)
        self._cache: dict[str, _Kind] = {}
        self._reads: dict[str, int] = {}
        self._dv: int | None = None
        self.db = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        with self.lock:
            if self.path != ":memory:":
                self.db.execute("pragma journal_mode=wal")
            self.db.execute("pragma synchronous=full")
            if sys.platform == "darwin":  # M9 1.18: on macOS fsync stops at the drive's cache without it
                self.db.execute("pragma fullfsync=1")
                self.db.execute("pragma checkpoint_fullfsync=1")
            self._assert_durable()
            try:
                entry_has_sums(self.db)  # #770: before SCHEMA writes anything to a file that is not a journal
                self.db.executescript(SCHEMA)
                self._sum_from = self._checksum_cutover()
            except (JournalCorrupt, sqlite3.DatabaseError):
                self.db.close()
                raise
            if self.meta("journal_id") is None:  # a new file: a new identity, written once
                jid = uuid.uuid4()
                self.db.execute("insert or ignore into meta (k, v) values ('journal_id', ?), ('epoch', ?), "
                                "('created', ?)", (jid.hex, str(jid.int % EPOCHS + 1),
                                                   self.now().astimezone(UTC).isoformat()))
        self.journal_id: str = str(self.meta("journal_id"))
        self.epoch: int = int(str(self.meta("epoch")))
        self.id_base: int = self.epoch * ID_SPAN
        if verify:
            try:
                self.verify()
            except JournalCorrupt:
                self.db.close()
                raise

    def _checksum_cutover(self) -> int:
        """#496: the first entry number that must carry a checksum, recorded once in `meta.checksum_from`. A file
        written before checksums gets the column now and keeps its entries as they are: they are accepted without
        one, and every entry appended from here on is protected. Column and record are one transaction.
        #770: only a file that IS such an older journal (`entry_has_sums`); any other entry table is refused."""
        if not entry_has_sums(self.db):
            self.db.execute("begin immediate")
            try:
                self.db.execute("alter table entry add column sum text")
                self._set_cutover(self.last_seq() + 1)
                self.db.execute("commit")
            except BaseException:
                self.db.execute("rollback")
                raise
        elif self.meta("checksum_from") is None:  # a new file (no entries yet)
            r = self.db.execute("select coalesce(max(seq), 0) from entry where sum is null").fetchone()
            self._set_cutover(int(r[0]) + 1)
        return int(str(self.meta("checksum_from")))

    def _set_cutover(self, seq: int) -> None:
        self.db.execute("insert into meta (k, v) values ('checksum_from', ?) on conflict(k) do update set v = ?",
                        (str(seq), str(seq)))

    def verify(self) -> int:
        """#496: every entry is what was appended, or JournalCorrupt naming the first one that is not. Returns how
        many entries carried a checksum. One pass in journal order.

        #543: first the file's structure (`check_structure`): the reads by kind are answered from the index
        `entry_kind_seq`, not from the rows this pass checks, so a damaged index must stop the journal too."""
        self.check_structure()
        n, prev = 0, None
        with self.lock:
            for seq, ts, kind, body, sum_ in self.db.execute("select seq, ts, kind, body, sum from entry "
                                                             "order by seq"):
                self._check(prev, seq, ts, kind, body, sum_)
                prev = sum_
                n += sum_ is not None
        return n

    # #551: every checked read of this journal goes through these two, so a damage is kept (`damage`) whoever
    # catches the error on the way; a read path that calls `checked`/`check_entry` itself would not keep it
    # (tests/dst/test_journal_damage_running.py checks that none does)
    def _check(self, prev, seq, ts, kind, body, sum_) -> None:
        try:
            check_entry(prev, seq, ts, kind, body, sum_, self._sum_from)
        except JournalCorrupt as e:
            self.damage = self.damage or e
            raise

    def _checked(self, rows: list) -> list:
        try:
            return checked(rows, self._sum_from)
        except JournalCorrupt as e:
            self.damage = self.damage or e
            raise

    def check_structure(self) -> None:
        """#543: `pragma integrity_check` over the whole file: every page, and every index against its table (a
        damaged kind index hid an entry from `entries(kinds=...)` and `count` while every checksum passed;
        `quick_check` does not compare an index with its table). Any finding, or a file SQLite cannot read, is
        JournalCorrupt: the engine stops with exit code 4. About 0.3 s on 600,000 entries. The owner rebuilds a
        damaged index with `python -m kaibot.engine.journal --reindex` (`reindex`), with the engine stopped."""
        try:
            with self.lock:
                rows = [str(r[0]) for r in self.db.execute("pragma integrity_check").fetchall()]
        except sqlite3.DatabaseError as e:
            raise JournalCorrupt(f"the journal file cannot be read: {e}") from e
        if rows != ["ok"]:
            raise JournalCorrupt("the journal file is damaged (" + "; ".join(rows[:3])[:300]
                                 + "): see docs/ops/ledger.md, Checksums")

    def reindex(self) -> dict:
        """#543, the owner's explicit word (`python -m kaibot.engine.journal --reindex`, the engine stopped): every
        index is rebuilt from its table, then the whole journal is checked again (structure and checksums). It
        repairs an index only: an entry that fails its checksum, or a damaged table, is still refused."""
        with self.lock:
            self.db.execute("reindex")
        self.verify()
        return {"reindexed": True, "entries": self.last_seq()}

    def reseal(self) -> dict:
        """The owner's explicit word (`python -m kaibot.engine.journal --reseal`) after an older release wrote
        entries without a checksum (a roll-back): they are accepted as they are and the cut-over moves past them.
        Every entry that has a checksum must still pass; one that does not is never accepted."""
        with self.lock:
            lo, hi = self.db.execute("select min(seq), max(seq) from entry where sum is null and seq >= ?",
                                     (self._sum_from,)).fetchone()
            old = self._sum_from
            if hi is not None:
                self._sum_from = int(hi) + 1
            try:
                self.verify()
            except JournalCorrupt:
                self._sum_from = old
                raise
            if hi is not None:
                self._set_cutover(self._sum_from)
        return {"accepted": [lo, hi] if hi is not None else None, "checksum_from": self._sum_from}

    def durability(self) -> dict:
        """The settings "durable when `append` returns" rests on, as SQLite reports them for this connection."""
        with self.lock:
            return {k: self.db.execute(f"pragma {k}").fetchone()[0]
                    for k in ("journal_mode", "synchronous", "fullfsync", "checkpoint_fullfsync")}

    def _assert_durable(self) -> None:
        """M9 1.18 (#443): SQLite does not raise when a pragma is not taken (a file system that cannot do
        write-ahead mode answers `delete`), so the settings are read back and a journal without them is refused."""
        d = self.durability()
        want: dict = {"synchronous": 2}  # FULL
        if self.path != ":memory:":
            want["journal_mode"] = "wal"
        if sys.platform == "darwin":
            want.update(fullfsync=1, checkpoint_fullfsync=1)
        wrong = {k: d[k] for k, v in want.items() if str(d[k]).lower() != str(v)}
        if wrong:
            self.db.close()
            raise DurabilityError(
                f"The journal {self.path} is not durable: " + ", ".join(
                    f"{k} is {v!r}, must be {want[k]!r}" for k, v in sorted(wrong.items()))
                + ". An entry could be lost in a crash or a power cut after the engine acted on it. Not starting "
                  "(docs/ops/ledger.md, 'Durability').")

    def meta(self, k: str) -> str | None:
        with self.lock:
            r = self.db.execute("select v from meta where k = ?", (k,)).fetchone()
        return r[0] if r else None

    def jseq(self, seq: int) -> int:
        """The key a row takes in Supabase: unique across journals."""
        return self.id_base + int(seq)

    def skip_to(self, seq: int) -> None:
        """The next entry gets a number above `seq` (adopting after a restore: keys Supabase holds are not reused).
        The entries themselves are untouched."""
        with self.lock:
            if seq > self.last_seq():
                self.db.execute("insert or ignore into sqlite_sequence (name, seq) values ('entry', 0)")
                self.db.execute("update sqlite_sequence set seq = ? where name = 'entry' and seq < ?", (seq, seq))

    def append(self, kind: str, body: dict) -> int:
        """Durable when it returns (one transaction, synchronous=FULL). #496: the entry carries a checksum over
        its number, time, kind and text, chained to the checksum of the entry before it."""
        text = json.dumps(body, default=_json, sort_keys=True, separators=(",", ":"))
        with self.lock:
            ts = self.now().astimezone(UTC).isoformat()
            self.db.execute("begin immediate")
            try:
                r = self.db.execute("select seq from sqlite_sequence where name = 'entry'").fetchone()
                seq = max(int(r[0]) if r else 0, self.last_seq()) + 1
                p = self.db.execute("select sum from entry order by seq desc limit 1").fetchone()
                self.db.execute("insert into entry (seq, ts, kind, body, sum) values (?, ?, ?, ?, ?)",
                                (seq, ts, kind, text, entry_sum(p[0] if p else None, seq, ts, kind, text)))
                same = self._unchanged()  # under the write lock: no other writer can commit before we do
                self.db.execute("commit")
            except BaseException:
                with contextlib.suppress(sqlite3.Error):
                    self.db.execute("rollback")
                raise
            c = self._cache.get(kind) if same else None
            if c is not None:
                c.add((seq, ts, kind, json.loads(text)))
            return seq

    # ---------------------------------------------------------------- the read cache (M10 1.24, #449)
    def _unchanged(self) -> bool:
        """Has nobody else written to the file since the cache was last known good? SQLite's `data_version` moves
        when ANOTHER connection commits (the owner's `reconcile --accept` while the engine runs, a repair tool,
        anything that changes an entry through SQLite), never for this connection's own writes. When it moved, the
        cache is dropped: the next read of each kind goes to the file and checks every checksum again (#496)."""
        v = int(self.db.execute("pragma data_version").fetchone()[0])
        if v == self._dv:
            return True
        self._cache.clear()
        self._dv = v
        return False

    def _cached(self, kind: str) -> _Kind | None:
        """The kind's entries in memory, or None for a kind that is not cached: the bulk kinds, and a kind on its
        first read (the folds a start makes once are not worth keeping: ten years of research orders)."""
        c = self._cache.get(kind)
        if c is not None:
            return c
        if kind in BULK_KINDS:
            return None
        self._reads[kind] = self._reads.get(kind, 0) + 1
        if self._reads[kind] < 2:
            return None
        rows = self.db.execute(f"select {SUM_COLUMNS} from entry where kind = ? order by seq", (kind,)).fetchall()
        c = self._cache[kind] = _Kind(self._checked(rows))
        return c

    def find(self, kind: str, **eq) -> list[dict]:
        """The bodies of the kind's entries whose top-level fields equal `eq` (e.g. `find("md_decision",
        strategy=..., session=...)`), in journal order: an index kept per kind and field set, updated on append.
        The same answer as filtering `entries(kinds=(kind,))`, without reading every entry of the kind."""
        fields = tuple(sorted(eq))
        with self.lock:
            self._unchanged()
            self._reads[kind] = max(self._reads.get(kind, 0), 1)  # an indexed kind is worth keeping at once
            c = self._cached(kind)
            if c is None:  # a bulk kind: the plain read
                return [b for _, _, _, b in self.entries(kinds=(kind,)) if all(b.get(f) == eq[f] for f in fields)]
            return c.find(fields, tuple(eq[f] for f in fields))

    def last(self, kind: str) -> tuple | None:
        """The newest entry of a kind, checked (#496), or None. One indexed row, whatever the size of the file."""
        with self.lock:
            rows = self.db.execute(f"select {SUM_COLUMNS} from entry where kind = ? order by seq desc limit 1",
                                   (kind,)).fetchall()
        got = self._checked(rows)
        return got[0] if got else None

    def at(self, seq: int) -> tuple | None:
        """#1442: the entry with this number, checked (#496), or None (never written, or skipped by `skip_to`)."""
        with self.lock:
            rows = self.db.execute(f"select {SUM_COLUMNS} from entry where seq = ?", (int(seq),)).fetchall()
        got = self._checked(rows)
        return got[0] if got else None

    def sum_at(self, seq: int) -> str | None:
        """#1442: the stored checksum of entry `seq` (None: no such entry, or one written before checksums)."""
        with self.lock:
            r = self.db.execute("select sum from entry where seq = ?", (int(seq),)).fetchone()
        return str(r[0]) if r and r[0] is not None else None

    def tip(self) -> tuple[int, str | None]:
        """#1442: the newest entry's number and checksum, read together (what a heartbeat names)."""
        with self.lock:
            r = self.db.execute("select seq, sum from entry order by seq desc limit 1").fetchone()
        return (int(r[0]), str(r[1]) if r[1] is not None else None) if r else (0, None)

    def entries(self, after: int = 0, kinds: tuple[str, ...] | None = None, limit: int | None = None) -> list:
        """#496: every entry returned was checked against its checksum (JournalCorrupt names the first that fails;
        nothing after it is returned)."""
        if kinds:
            with self.lock:
                self._unchanged()
                cs = [self._cached(k) for k in dict.fromkeys(kinds)]
                if all(c is not None for c in cs):
                    out = [e for c in cs for e in c.copy(after)]
                    if len(cs) > 1:
                        out.sort(key=lambda e: e[0])
                    return out[: int(limit)] if limit else out
        q, args = f"select {SUM_COLUMNS} from entry where seq > ?", [after]
        if kinds:
            q += f" and kind in ({','.join('?' * len(kinds))})"
            args += list(kinds)
        q += " order by seq"
        if limit:
            q += f" limit {int(limit)}"
        with self.lock:
            rows = self.db.execute(q, args).fetchall()
        return self._checked(rows)

    def stream(self, after: int = 0, kinds: tuple[str, ...] | None = None, chunk: int = 2000):
        """`entries`, a chunk at a time: a fold over a year of rows never holds them all at once (M10 1.24)."""
        while True:
            got = self.entries(after=after, kinds=kinds, limit=chunk)
            yield from got
            if len(got) < chunk:
                return
            after = got[-1][0]

    def last_seq(self) -> int:
        with self.lock:
            return int(self.db.execute("select coalesce(max(seq), 0) from entry").fetchone()[0])

    def count(self, kinds: tuple[str, ...], after: int = 0) -> int:
        q = f"select count(*) from entry where seq > ? and kind in ({','.join('?' * len(kinds))})"
        with self.lock:
            return int(self.db.execute(q, (after, *kinds)).fetchone()[0])

    def cursor(self, name: str) -> int:
        with self.lock:
            r = self.db.execute("select seq from cursor where name = ?", (name,)).fetchone()
        return int(r[0]) if r else 0

    def set_cursor(self, name: str, seq: int) -> None:
        with self.lock:
            self.db.execute("insert into cursor (name, seq) values (?, ?) on conflict(name) do update set seq = ?",
                            (name, seq, seq))

    def id_map(self, name: str) -> dict[tuple[str, int], int]:
        """Engine id -> database id, for rows a replica received before migration 0018 (it assigned the id)."""
        with self.lock:
            rows = self.db.execute("select tbl, engine_id, db_id from idmap where name = ?", (name,)).fetchall()
        return {(t, int(e)): int(d) for t, e, d in rows}

    def map_id(self, name: str, table: str, engine_id: int, db_id: int) -> None:
        with self.lock:
            self.db.execute("insert or replace into idmap (name, tbl, engine_id, db_id) values (?, ?, ?, ?)",
                            (name, table, int(engine_id), int(db_id)))

    def close(self) -> None:
        with self.lock:
            self.db.close()


class _Kind:
    """One kind's entries as a checked read returned them (`rows`, never handed out) plus this journal's own
    appends. Every read gets its own copy, as it did when each read parsed the file: a caller may change what it
    was given. `marshal` makes that copy in a third of the time `json` takes to parse the text again."""

    def __init__(self, rows: list) -> None:
        self.rows = rows
        self.seqs = [r[0] for r in rows]
        self.blob: bytes | None = None
        self.keyed: dict[tuple, dict[tuple, list[int]]] = {}

    def add(self, row: tuple) -> None:
        self.rows.append(row)
        self.seqs.append(row[0])
        self.blob = None
        for fields, idx in self.keyed.items():
            idx.setdefault(_key(row[3], fields), []).append(len(self.rows) - 1)

    def copy(self, after: int = 0) -> list:
        if after > 0:
            return marshal.loads(marshal.dumps(self.rows[bisect_right(self.seqs, after):]))
        if self.blob is None:
            self.blob = marshal.dumps(self.rows)
        return marshal.loads(self.blob)

    def find(self, fields: tuple, values: tuple) -> list[dict]:
        idx = self.keyed.get(fields)
        if idx is None:
            idx = self.keyed[fields] = {}
            for i, r in enumerate(self.rows):
                idx.setdefault(_key(r[3], fields), []).append(i)
        try:
            at = idx.get(values, [])
        except TypeError:  # a value that cannot be a key (a list): no entry equals it by this index; filter
            at = [i for i, r in enumerate(self.rows) if all(r[3].get(f) == v for f, v in zip(fields, values,
                                                                                               strict=True))]
        return marshal.loads(marshal.dumps([self.rows[i][3] for i in at]))


def _key(body: dict, fields: tuple) -> tuple:
    """The index key of an entry: its values of `fields`; a value that cannot be hashed (a list, a dict) is keyed
    by its JSON text, which no scalar a caller asks for equals."""
    out = []
    for f in fields:
        v = body.get(f)
        scalar = isinstance(v, str | int | float | bool | type(None))
        out.append(v if scalar else ("json", json.dumps(v, sort_keys=True)))
    return tuple(out)


def checked(rows: list, sum_from: int) -> list:
    """Rows of SUM_COLUMNS as `(seq, ts, kind, body)` with the body parsed, each one checked first (#496)."""
    out = []
    for s, ts, k, b, sum_, prev in rows:
        check_entry(prev, s, ts, k, b, sum_, sum_from)
        out.append((s, ts, k, json.loads(b)))
    return out


class JournalCorrupt(RuntimeError):
    """#496: an entry is not what was appended (its checksum fails, or it has none after the cut-over)."""


class BootstrapError(RuntimeError):
    pass


class DurabilityError(RuntimeError):
    """The journal file is not in write-ahead mode with synchronous=FULL (and `fullfsync` on macOS)."""


class SnapshotMismatch(RuntimeError):
    """M10 1.24: the store's state in memory is not what a fold of the whole journal gives. No snapshot."""


class IdentityError(RuntimeError):
    """This journal is not the newest one Supabase has seen (a stale standby or a restored backup)."""


class IdentityUnreadable(IdentityError):
    """M10 1.25: Supabase could not be read for the check (nothing is known either way)."""


class JournalStore:
    """The engine's store (the interface of engine/store.Store) on top of the journal. `remote` is the Supabase
    store (None in research: then every table is local)."""

    def __init__(self, journal: Journal, remote=None, *, live: bool = False, id_base: int = 0,
                 breaker_s: float = 30.0, mono: Callable[[], float] = time.monotonic,
                 keep: Callable[[str], bool] | None = None, snapshots: bool = True):
        """`live`: ids come from this journal's own range (`epoch << 32`), unique across journals; else from
        `id_base` up (research: 1, 2, 3, ...).

        M10 1.24 (#449). `keep(table)`: False for a table whose rows are not kept in memory (`live_store`: the
        minute rows); the journal has them, the replicator sends them from there, and a `select` of such a table
        folds them from the journal when asked. `snapshots`: start from the newest `snapshot` entry and fold only
        what came after it (False: fold everything, which is what a snapshot is checked against)."""
        self.journal, self.remote = journal, remote
        self.id_base = journal.id_base if live else id_base
        self._id_hi = self.id_base + ID_SPAN if live else None
        self.breaker_s, self.mono = breaker_s, mono
        self._keep = keep or (lambda table: True)
        self._open_until = -1.0  # remote reads are skipped until then (after a failure)
        # Audit 6, E36-3 (#1540): the heartbeat has its own breaker. With one shared breaker a remote read that kept
        # failing (the commands read, called before the beat in every loop pass) re-opened it before every beat, and
        # no heartbeat was sent at all: a healthy engine looked dead to the watchdog and the dead-man
        self._beat_open_until = -1.0
        self.tables: dict[str, list[dict]] = {}
        self.applied: set = set()  # command ids this engine has applied (the update may not have reached Supabase)
        self.beats: dict = {}
        self._max_id = self.id_base
        self._prev_hash: str | None = None
        # other journals this one has seen in Supabase and accepted (at its bootstrap, or adopted): id -> seq,
        # epoch -> the highest journal number of theirs it knew of
        self.known_journals: dict[str, int] = {}
        self.known_epochs: dict[int, int] = {}
        self.snapshot_from: int | None = None  # the entry number of the snapshot this start folded from
        self.snapshot_problem: str | None = None  # why the newest snapshot was not used (then: a full fold)
        after = self._load_snapshot() if snapshots else 0
        read = getattr(journal, "stream", None) or journal.entries  # a read-only journal has `entries` alone
        for _, _, kind, op in read(after=after, kinds=("row", "import", "bootstrap", "adopt")):
            if kind in ("bootstrap", "adopt"):
                self._prev_hash = op.get("prev_hash") or self._prev_hash
                self._know(op)
                continue
            self._apply(op)

    # ---------------------------------------------------------------- snapshots (M10 1.24, #449)
    def state(self) -> dict:
        """Everything the fold builds, as JSON: what a snapshot holds and what two folds are compared by."""
        return {"tables": {t: rows for t, rows in sorted(self.tables.items()) if rows},
                "applied": sorted(self.applied), "max_id": self._max_id, "prev_hash": self._prev_hash,
                "known_journals": dict(sorted(self.known_journals.items())),
                "known_epochs": {str(k): v for k, v in sorted(self.known_epochs.items())},
                "dropped": sorted(t for t in MINUTE_TABLES if not self._keep(t))}

    def _load_snapshot(self) -> int:
        """Take the newest snapshot's state; returns the entry number the fold goes on from (0: no snapshot, or
        one that cannot be used: then everything is folded, as before snapshots, and `snapshot_problem` says why).
        The entry is checked like every other (#496); its own digest and the store's settings are checked here."""
        last = getattr(self.journal, "last", None)  # a read-only journal (scripts/preview_next_send.py) has no
        got = last("snapshot") if callable(last) else None  # `last()`; its `last` is a number: no snapshot read
        if got is None:
            return 0
        seq, _, _, b = got
        st = b.get("state") or {}
        why = None
        if b.get("v") != SNAPSHOT_V:
            why = f"version {b.get('v')!r}"
        elif b.get("digest") != state_digest(st):
            why = "its digest does not match its state"
        elif b.get("id_base") != self.id_base or st.get("dropped") != sorted(
                t for t in MINUTE_TABLES if not self._keep(t)):
            why = "taken by a store with other settings"
        elif not isinstance(b.get("upto"), int) or not 0 <= b["upto"] < seq:
            why = f"it covers entries up to {b.get('upto')!r}"
        if why is not None:
            self.snapshot_problem = f"snapshot entry {seq} not used ({why}): every entry is folded"
            log.warning("journal %s", self.snapshot_problem)
            return 0
        self.tables = {t: list(rows) for t, rows in st["tables"].items()}
        self.applied = set(st["applied"])
        self._max_id, self._prev_hash = int(st["max_id"]), st["prev_hash"]
        self.known_journals = {k: int(v) for k, v in st["known_journals"].items()}
        self.known_epochs = {int(k): int(v) for k, v in st["known_epochs"].items()}
        self.snapshot_from = seq
        return int(b["upto"])

    def snapshot(self, reason: str = "") -> dict:
        """Write a `snapshot` entry: this store's state after entry `upto`, so the next start folds only what came
        after it. Before it is written the WHOLE journal is folded again from its first entry, snapshots ignored,
        and the result must equal the state in memory; if not, nothing is written and SnapshotMismatch names the
        difference (the journal is the truth: restart to fold it). Called with the market closed: the check takes
        as long as a start without a snapshot. A snapshot is never sent to Supabase and changes no other entry."""
        with self.journal.lock:
            upto = self.journal.last_seq()
            mine = canon(self.state())
            full = canon(JournalStore(self.journal, None, live=self._id_hi is not None, id_base=self.id_base,
                                      keep=self._keep, snapshots=False).state())
            if mine != full:
                diff = sorted(k for k in mine if mine[k] != full[k])
                tables = sorted(t for t in set(mine["tables"]) | set(full["tables"])
                                if mine["tables"].get(t) != full["tables"].get(t))
                raise SnapshotMismatch(
                    f"no snapshot written: the state in memory differs from a fold of the whole journal up to "
                    f"entry {upto} in {', '.join(diff)}" + (f" (tables: {', '.join(tables)})" if tables else ""))
            body = {"v": SNAPSHOT_V, "upto": upto, "id_base": self.id_base, "digest": state_digest(mine),
                    "reason": reason, "run_id": (self.active_run() or {}).get("id"), "state": mine}
            seq = self.journal.append("snapshot", body)
        return {"seq": seq, "upto": upto, "digest": body["digest"],
                "rows": sum(len(r) for r in mine["tables"].values())}

    def snapshot_due(self, now: datetime) -> str | None:
        """Why a snapshot should be written now, or None: there is none yet, the newest one is of an earlier
        month (UTC), or of another run than the active one."""
        last = getattr(self.journal, "last", None)  # a read-only journal (scripts/preview_next_send.py) has no
        got = last("snapshot") if callable(last) else None  # `last()`; its `last` is a number: no snapshot read
        if got is None:
            return "first" if self.journal.last_seq() else None
        _, ts, _, b = got
        if str(ts)[:7] != now.astimezone(UTC).isoformat()[:7]:
            return "month"
        run = (self.active_run() or {}).get("id")
        return "run" if run is not None and b.get("run_id") != run else None

    def _know(self, op: dict) -> None:
        for k, v in (op.get("known") or {}).items():
            self.known_journals[k] = max(int(v), self.known_journals.get(k, 0))
        for k, v in (op.get("epochs") or {}).items():
            self.known_epochs[int(k)] = max(int(v), self.known_epochs.get(int(k), 0))
        if op.get("id_floor"):
            self._max_id = max(self._max_id, int(op["id_floor"]))

    # ---------------------------------------------------------------- the fold
    def _apply(self, op: dict) -> None:
        t, kind = op["table"], op["op"]
        if not self._keep(t):  # M10 1.24: a minute row is not kept; its id still counts (ids are never reused)
            i = op["row"].get("id") if kind == "insert" else None
            if isinstance(i, int) and self._ours(i):
                self._max_id = max(self._max_id, i)
            return
        _fold_row(self.tables.setdefault(t, []), op)
        if kind == "insert":
            row = op["row"]
            if isinstance(row.get("id"), int) and self._ours(row["id"]):
                self._max_id = max(self._max_id, row["id"])
            if t == "event" and row.get("hash"):
                self._prev_hash = row["hash"]
        elif kind == "update" and t == "command" and "applied_at" in op["values"]:
            self.applied.add(str(op["match"].get("id")))

    def _from_journal(self, table: str) -> list[dict]:
        """The rows of a table that is not kept in memory, folded from the journal now (every entry checked). A
        full read of the journal's rows: for a tool or a test, never for the tick."""
        rows: list[dict] = []
        read = getattr(self.journal, "stream", None) or self.journal.entries
        for _, _, _, op in read(kinds=("row", "import")):
            if op.get("table") == table:
                _fold_row(rows, op)
        return rows

    def _ours(self, i: int) -> bool:
        """An id from this journal's range (imported rows of another journal keep theirs)."""
        return i >= self.id_base and (self._id_hi is None or i < self._id_hi)

    def _write(self, op: dict) -> dict:
        op = canon(op)
        self.journal.append("row", op)  # durable first
        self._apply(op)
        return op

    def _local(self, table: str) -> bool:
        return self.remote is None or table in LOCAL_TABLES

    # ---------------------------------------------------------------- remote, guarded
    def remote_ok(self) -> bool:
        return self.remote is not None and self.mono() >= self._open_until

    def _remote(self, fn: Callable[[], Any], beat: bool = False) -> Any:
        """A remote call behind a breaker: after a failure, calls are skipped for `breaker_s`. `beat`: the
        heartbeat's own breaker (E36-3), which no other call opens and which opens no other call's."""
        from kaibot.engine.store import StoreError

        until = self._beat_open_until if beat else self._open_until
        if self.remote is None or self.mono() < until:
            raise StoreError("supabase skipped: unreachable a moment ago (breaker open)")
        try:
            return fn()
        except Exception:
            if beat:
                self._beat_open_until = self.mono() + self.breaker_s
            else:
                self._open_until = self.mono() + self.breaker_s
            raise

    def _quick(self):
        q = getattr(self.remote, "quick", None)
        return q() if q is not None else self.remote

    # ---------------------------------------------------------------- the Store interface
    def insert(self, table: str, row, returning: bool = True):
        if not self._local(table):
            return self.remote.insert(table, row, returning=returning)
        rows = row if isinstance(row, list) else [row]
        out = []
        for r in rows:
            r = dict(r)
            r.setdefault("id", self._new_id())
            if table in DEFAULT_TS:
                r.setdefault(DEFAULT_TS[table], datetime.now(UTC))
            if table == "run":
                r.setdefault("kind", "paper")
            op = self._write({"op": "insert", "table": table, "row": r})
            out.append(self.tables[table][-1] if self._keep(table) else op["row"])
        return out[0] if isinstance(row, dict) else out

    def upsert(self, table: str, row, on_conflict: str):
        if not self._local(table):
            return self.remote.upsert(table, row, on_conflict)
        for r in row if isinstance(row, list) else [row]:
            self._write({"op": "upsert", "table": table, "row": dict(r), "on_conflict": on_conflict})
        return None

    def update(self, table: str, match: dict, values: dict):
        if not self._local(table):
            return self.remote.update(table, match, values)
        self._write({"op": "update", "table": table, "match": dict(match), "values": dict(values)})
        return None

    def select(self, table: str, params: dict) -> list[dict]:
        if not self._local(table):
            return self._remote(lambda: self._quick().select(table, params))
        if not self._keep(table):
            return select_rows(self._from_journal(table), params)
        return select_rows(self.tables.get(table, []), params)

    def rpc(self, fn: str, args: dict) -> Any:
        return self.remote.rpc(fn, args)

    def heartbeat(self, process: str, detail: dict) -> None:
        """Straight to Supabase (the watchdog and the dead-man read it there), quickly or not at all."""
        if self.remote is None:
            self.beats[process] = detail
            return
        # which journal runs this engine, and how far it is: what the next start checks (verify_identity)
        # #1442: with the checksum of that entry, so a forked copy of this journal (same id, other entries under the
        # same numbers) is told from the file that ran
        seq, sm = self.journal.tip()
        detail = {**detail, "journal": {"id": self.journal.journal_id, "seq": seq, **({"sum": sm} if sm else {})}}
        self.beats[process] = detail
        try:
            self._remote(lambda: self._quick().heartbeat(process, detail), beat=True)
        except Exception as e:  # Supabase down: the watchdog will see a stale heartbeat; trading carries on
            log.warning("heartbeat not sent: %s", str(e)[:120])

    def event(self, kind: str, detail: dict, run_id: int | None = None) -> None:
        """The hash-chained event log, chained in the journal (the chain is this engine's own)."""
        # M10 1.22 (#447): one registry of names; never stops a write here. #833: a critical event's alarm line
        first = event_names.note(kind, detail)
        payload = canon(detail)
        ts = datetime.now(UTC)
        h = hashlib.sha256(
            f"{self._prev_hash or ''}|{ts.isoformat()}|{kind}|{json.dumps(payload, sort_keys=True)}".encode()
        ).hexdigest()
        self.insert("event", {"ts": ts, "run_id": run_id, "type": kind, "payload": payload,
                              "prev_hash": self._prev_hash, "hash": h}, returning=False)
        self._prev_hash = h
        if first:  # audit 2, 5.13 (#693): an unregistered name, the first time: one visible warning after it
            try:
                self.event("unregistered_event", event_names.unregistered(kind), run_id)
            except Exception:  # the event itself is written: the warning about it must never fail its caller
                event_names.log.exception("unregistered_event for %r not written", kind)

    def pending_commands(self) -> list[dict]:
        """The dashboard's commands. Supabase down: none (they wait there), and the loop goes on."""
        if self.remote is None:
            rows = [c for c in self.tables.get("command", []) if c.get("applied_at") is None]
        else:
            try:
                rows = self._remote(lambda: self._quick().pending_commands())
            except Exception as e:
                log.warning("commands not read (%s): trading and stops carry on", str(e)[:120])
                return []
        return [c for c in rows if str(c.get("id")) not in self.applied]

    def mark_applied(self, cmd_id: int, payload_update: dict | None = None) -> None:
        vals: dict = {"applied_at": datetime.now(UTC)}
        if payload_update is not None:
            vals["payload"] = payload_update
        self._write({"op": "update", "table": "command", "match": {"id": cmd_id}, "values": vals})
        self.applied.add(str(cmd_id))  # after the write: one that failed leaves the command pending

    def active_run(self) -> dict | None:
        rows = [r for r in self.tables.get("run", []) if r.get("kind", "paper") == "paper"
                and r.get("status") in ("scheduled", "running", "paused")]
        return max(rows, key=lambda r: r["id"]) if rows else None

    def open_trades(self, run_id: int) -> list[dict]:
        return sorted((t for t in self.tables.get("trade", []) if str(t.get("run_id")) == str(run_id)
                       and t.get("exit_ts") is None), key=lambda t: t["id"])

    def run_realized(self, run_id: int) -> float:
        return float(sum(min(float(r["pnl_venue"]), float(r["pnl_shadow"]))
                         for r in self.tables.get("daily_result", []) if str(r.get("run_id")) == str(run_id)))

    def __getattr__(self, name: str):  # lease_acquire, lease_renew, lease_release, lease_row, ...: Supabase's
        if name.startswith("_") or self.__dict__.get("remote") is None:
            raise AttributeError(name)
        return getattr(self.remote, name)

    # ---------------------------------------------------------------- ids and bootstrap
    def _new_id(self) -> int:
        self._max_id += 1
        return self._max_id

    def observe(self, process: str = "engine") -> dict:
        """What Supabase says about the journals that have written to it (read at start, fail closed):

        - `heartbeat`: the journal the engine's last heartbeat came from, and how far it was (id, seq);
        - `latest`: with 0018, the epoch and number of the newest row of each jseq table (None before 0018);
        - `ours`: with 0018, the highest journal number and id of this journal's own range found there."""
        hb = self.remote.select("heartbeat", {"process": f"eq.{process}"})
        detail = (hb[0].get("detail") or {}) if hb else {}
        j = detail.get("journal") if isinstance(detail, dict) else None
        out: dict = {"heartbeat": {"id": j.get("id"), "seq": int(j.get("seq") or 0), "host": detail.get("host"),
                                   **({"sum": j["sum"]} if j.get("sum") else {})}
                     if isinstance(j, dict) and j.get("id") else None, "latest": None, "ours": None}
        self._our_rows = {}  # #1442: the newest row of this journal's range per jseq table (`_forked`)
        lo, hi = self.journal.id_base, self.journal.id_base + ID_SPAN
        try:
            latest, seq, ids, rows = {}, 0, 0, {}
            for t in sorted(JSEQ_TABLES):
                r = self.remote.select(t, {"select": "jseq", "jseq": "not.is.null", "order": "id.desc", "limit": "1"})
                if r and r[0].get("jseq") is not None:
                    latest[t] = divmod(int(r[0]["jseq"]), ID_SPAN)
                r = self.remote.select(t, {"select": "*", "and": f"(jseq.gte.{lo},jseq.lt.{hi})",
                                           "order": "jseq.desc", "limit": "1"})
                if r:
                    seq = max(seq, int(r[0]["jseq"]) - lo)
                    rows[t] = r[0]  # #1442: the row itself, to compare with this file's entry of that number
            for t in sorted(ID_TABLES):
                r = self.remote.select(t, {"select": "id", "and": f"(id.gte.{lo},id.lt.{hi})", "order": "id.desc",
                                           "limit": "1"})
                if r:
                    ids = max(ids, int(r[0]["id"]))
        except Exception as e:
            if not _schema_missing(e):
                raise
            return out  # before 0018: no jseq; the heartbeat is all there is
        out["latest"], out["ours"] = latest, {"seq": seq, "id": ids}
        self._our_rows = rows
        return out

    def _forked(self, obs: dict) -> list[str]:
        """#1442: is this file a forked copy of its journal (one journal id and epoch in two files, both written
        after the copy)? Entry numbers cannot tell: the copy that did not run can hold MORE entries (a local record
        at every refused start) than Supabase saw from the one that ran. So the entries Supabase last saw from this
        journal must be this file's entries under those numbers: the heartbeat's entry by its checksum, and the
        newest replicated row of each jseq table by its table and values. An entry this file does not hold yet is
        the restored-backup check's case, not this one."""
        out, j = [], self.journal
        hb = obs.get("heartbeat")
        # what an adoption (`--adopt-journal`) accepted stays accepted: only entries beyond what it saw are judged
        if hb and hb["id"] == j.journal_id and hb.get("sum") and 0 < hb["seq"] <= j.last_seq() \
                and hb["seq"] > self.known_journals.get(j.journal_id, -1):
            mine = j.sum_at(hb["seq"])
            if mine is not None and mine != str(hb["sum"]):
                out.append(f"forked copy: the engine's last heartbeat came from another file of this journal (its "
                           f"entry {hb['seq']} is not this file's entry {hb['seq']})")
        for t, row in sorted((getattr(self, "_our_rows", None) or {}).items()):
            n = int(row["jseq"]) - j.id_base
            if not 0 < n <= j.last_seq() or n <= self.known_epochs.get(j.epoch, -1):
                continue
            e = j.at(n)
            if e is None:  # a number skipped by an adoption (`skip_to`): nothing of this file's to compare
                continue
            op = e[3] if e[2] == "row" else None
            same = isinstance(op, dict) and op.get("table") == t and op.get("op") == "insert" and all(
                _same(v, row.get(k)) for k, v in (op.get("row") or {}).items()
                if k in row and k != "id" and not (isinstance(v, int) and not isinstance(v, bool)))
            if not same:
                out.append(f"forked copy: Supabase's {t} row of entry {n} of this journal is not this file's entry "
                           f"{n} ({e[2]}): another file of this journal ran after the "
                           "copy")
                break
        return out

    @staticmethod
    def _seen_now(obs: dict) -> dict:
        """The other journals in an observation, as a bootstrap or adopt entry records them."""
        hb = obs.get("heartbeat")
        epochs: dict[str, int] = {}
        for ep, n in (obs.get("latest") or {}).values():
            epochs[str(ep)] = max(n, epochs.get(str(ep), 0))
        return {"known": {hb["id"]: hb["seq"]} if hb else {}, "epochs": epochs}

    def verify_identity(self, process: str = "engine", adopt: bool = False) -> dict:
        """At every start, after the lease and the bootstrap: is this journal the newest one Supabase has seen?
        A stale standby (another journal ran the engine since this one last did) or a restored backup (Supabase
        holds rows of this journal beyond the end of the file) would replay old state and reuse keys, so the
        engine refuses to start (IdentityError) unless `adopt` (`--adopt-journal`, docs/ops/ledger.md): then the
        journal accepts what it sees, skips past its own keys found there, and says so in an event."""
        if self.remote is None:
            return {}
        try:
            obs = self.observe(process)
        except Exception as e:
            raise IdentityUnreadable(f"Supabase cannot be read to check the journal ({str(e)[:160]}). Not "
                                     "starting.") from None
        me, last = self.journal.journal_id, self.journal.last_seq()
        problems = []
        hb = obs["heartbeat"]
        if hb and hb["id"] == me and hb["seq"] > last:
            problems.append(f"restored backup: the engine's last heartbeat came from this journal at entry "
                            f"{hb['seq']}, but the file ends at entry {last}")
        elif hb and hb["id"] != me and hb["seq"] > self.known_journals.get(hb["id"], -1):
            problems.append(f"stale standby: another journal ({hb['id'][:8]}, host {hb.get('host')}) ran the engine "
                            f"after this one last did (its entry {hb['seq']})")
        ours = obs.get("ours") or {}
        if ours.get("seq", 0) > last or ours.get("id", 0) > self._max_id:
            problems.append(f"restored backup: Supabase holds rows of this journal up to entry {ours.get('seq')} / "
                            f"id {ours.get('id')}, beyond the end of the file (entry {last}, id {self._max_id})")
        problems += self._forked(obs)
        for t, (ep, n) in sorted((obs.get("latest") or {}).items()):
            if ep != self.journal.epoch and n > self.known_epochs.get(ep, -1):
                problems.append(f"stale standby: the newest {t} row in Supabase comes from another journal "
                                f"(epoch {ep}, entry {n}) this one has never seen")
                break
        if not problems:
            return {"ok": True, **obs}
        if not adopt:
            raise IdentityError(
                "This journal is not the newest one Supabase has seen: " + "; ".join(problems) + ". Not starting "
                "(it would trade on old state and its rows would collide in Supabase). See docs/ops/ledger.md "
                "'Taking over': move the file aside to start a fresh journal from Supabase, or, if this file is "
                "the true state, start once with --adopt-journal.")
        floor_seq = max(ours.get("seq", 0), last)
        self.journal.skip_to(floor_seq)
        body = {**self._seen_now(obs), "id_floor": max(ours.get("id", 0), self._max_id), "problems": problems,
                "skipped_to": floor_seq}
        self.journal.append("adopt", body)
        self._know(body)
        log.warning("journal adopted with --adopt-journal: %s", "; ".join(problems))
        self.event("journal_adopted", {"journal": me, "problems": problems, "skipped_to": floor_seq},
                   (self.active_run() or {}).get("id"))
        return {"ok": True, "adopted": problems, **obs}

    def bootstrap(self, process: str = "engine") -> dict:
        """First start of a journal on a machine: copy the active run's rows from Supabase, so the engine reads the
        same state it would have read there. Done once per journal. An empty journal with Supabase unreachable
        refuses to start (fail closed): the engine would not know its own open positions."""
        from kaibot.engine import takeover

        if self.remote is None or self.journal.count(("bootstrap",)):
            return {"imported": 0}
        try:
            run = self.remote.active_run()
            rows: dict[str, list[dict]] = {}
            hb: list[dict] = []
            if run:
                rid = run["id"]
                q = {"run_id": f"eq.{rid}"}
                rows["run"] = [run]
                # R2-ENGINE-1: a run-wide read can pass Supabase's 1,000 rows an answer: paged, complete or refused
                for t, key in RUN_TABLES.items():
                    rows[t] = read_all(self.remote, t, q, key)
                # E26-2 (audit 6, #1534): the multi-day book's closes and sleeves, which the engine imports into the
                # ledger at its start (Bookkeeping._import_book, engine/takeover.py); with the old engine's last
                # book line (its journalled peak), read before this engine writes a heartbeat of its own
                rows.update(takeover.read_book(self.remote, rid))
                hb = self.remote.select("heartbeat", {"process": f"eq.{process}"})
                rows["event"] += read_all(self.remote, "event", {**q, "type": "eq.engine_start"}, ("id",))
                rows["signal"] = self.remote.select("signal", {**q, "mode": "eq.live", "order": "id.desc",
                                                               "limit": "200"})
                ids = ",".join(str(r["id"]) for r in rows["signal"])
                if ids:
                    for t in ("gate_run", "order"):
                        rows[t] = read_all(self.remote, t, {"signal_id": f"in.({ids})"}, ("id",))
            # #206 (QA-Ops second key on #207): a multi-day rule's retirement holds across runs, so a new journal
            # copies every retirement and re-enabling, whichever run wrote it (live_daily.LiveDaily.retirement reads
            # them from the halt table); else a new journal with a later run would bring a retired rule back.
            have = {r.get("id") for r in rows.get("halt", [])}
            rows["halt"] = rows.get("halt", []) + [
                r for r in read_all(self.remote, "halt", {"kind": "in.(multi_day_retired,multi_day_reenabled)"},
                                    ("id",))
                if r.get("id") not in have]
            tip = engine_chain_tip(self.remote)  # E36-8 (#1592): the engine's own newest row (writer null)
            seen = self._seen_now(self.observe(process))  # the journals before this one: known, not newer
        except takeover.HoldingsMissing as e:
            raise BootstrapError(f"The journal is new and {e}. Not starting.") from None
        except Exception as e:
            raise BootstrapError(
                f"The journal is new and Supabase cannot be read ({str(e)[:160]}). The engine needs Supabase once, "
                "to copy the active run into the journal. Not starting.") from None
        n = 0
        for t, rs in rows.items():
            for r in sorted(rs, key=lambda r: (r.get("id") or 0)) if t != "signal" else reversed(rs):
                op = canon({"op": "insert", "table": t, "row": r})
                self.journal.append("import", op)
                self._apply(op)
                n += 1
        prev = tip
        body = {"run_id": run and run["id"], "rows": n, "prev_hash": prev, **seen}
        book_line = takeover_book_line(hb if run else [], self.journal.journal_id)
        if book_line is not None and str(book_line.get("run_id")) == str(run["id"]):
            body["book_line"] = book_line
        self.journal.append("bootstrap", body)
        self._know(body)
        # #1112: as the fold does (`bootstrap` entries after the imports), the chain goes on from Supabase's newest
        # event, not from the last imported `engine_start`; else snapshot() refuses until the first new event
        self._prev_hash = prev or self._prev_hash
        return {"imported": n, "run_id": run and run["id"]}


def takeover_book_line(heartbeat_rows, journal_id) -> dict | None:
    from kaibot.engine.takeover import book_line_of

    return book_line_of(heartbeat_rows, journal_id)


def _fold_row(rows: list[dict], op: dict) -> None:
    """One `row` / `import` entry applied to its table's rows."""
    kind = op["op"]
    if kind == "insert":
        rows.append(dict(op["row"]))
    elif kind == "update":
        for r in rows:
            if all(str(r.get(k)) == str(v) for k, v in op["match"].items()):
                r.update(op["values"])
    elif kind == "upsert":
        keys = op["on_conflict"].split(",")
        row = op["row"]
        for r in rows:
            if all(str(r.get(k)) == str(row.get(k)) for k in keys):
                r.update(row)
                break
        else:
            rows.append(dict(row))


def state_digest(state: dict) -> str:
    return hashlib.sha256(json.dumps(state, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def live_store(journal: Journal, remote, **kw) -> JournalStore:
    """The paper engine's store (engine/__main__.py): ids from the journal's own range, and the minute rows
    (MINUTE_TABLES: 390 a session, each with every open position's mark) not kept in memory. They were the bulk of
    a year's state and nothing in the engine reads them back; the journal holds them and the replicator sends
    them to Supabase from there."""
    return JournalStore(journal, remote, live=True, keep=lambda table: table not in MINUTE_TABLES, **kw)


def select_rows(rows: list[dict], params: dict) -> list[dict]:
    """The PostgREST filters the engine uses: eq, neq, lt, lte, gt, gte, is.null, in.(...); order by any columns
    (asc / desc); offset; limit. `select` is ignored (whole rows come back)."""
    out = list(rows)
    conds = [(k, v) for k, v in params.items() if k not in ("order", "limit", "select", "offset", "and")]
    for part in str(params.get("and") or "").strip("()").split(","):  # and=(col.op.val,...)
        if part:
            col, _, rest = part.partition(".")
            conds.append((col, rest))
    for k, v in conds:
        op, _, val = str(v).partition(".")
        if op == "not" and val == "is.null":
            out = [r for r in out if r.get(k) is not None]
            continue
        if op == "eq":
            out = [r for r in out if _s(r.get(k)) == val]
        elif op == "neq":
            out = [r for r in out if _s(r.get(k)) != val]
        elif op in ("lt", "lte", "gt", "gte"):
            out = [r for r in out if r.get(k) is not None and _cmp(op, r.get(k), val)]
        elif op == "is" and val == "null":
            out = [r for r in out if r.get(k) is None]
        elif op == "in":
            opts = set(val.strip("()").split(","))
            out = [r for r in out if _s(r.get(k)) in opts]
    for part in reversed([p for p in str(params.get("order") or "").split(",") if p]):
        col, _, how = part.partition(".")
        out.sort(key=lambda r: (r.get(col) is None, r.get(col) if r.get(col) is not None else 0),
                 reverse=how.startswith("desc"))
    if "offset" in params:
        out = out[int(params["offset"]):]
    if "limit" in params:
        out = out[: int(params["limit"])]
    return out


def _cmp(op: str, v, b: str) -> bool:
    """Numbers as numbers (ids, jseq), the rest as text (ISO dates and times sort as text)."""
    a: Any = _s(v)
    c: Any = b
    if isinstance(v, int | float) and not isinstance(v, bool):
        with contextlib.suppress(ValueError):
            a, c = float(v), float(b)
    return {"lt": a < c, "lte": a <= c, "gt": a > c, "gte": a >= c}[op]


def _s(v) -> str:
    return "true" if v is True else "false" if v is False else str(v)


# ---------------------------------------------------------------- replication
class Replicator:
    """Sends the journal's `row` entries to Supabase in order. Never raises out of `pump`: a failure stops this
    pass, is remembered (`last_error`) and retried by the next one."""

    def __init__(self, journal: Journal, remote, name: str = "supabase", batch: int = 500,
                 schema: str | None = None):
        self.journal, self.remote, self.name, self.batch = journal, remote, name, batch
        self.schema = schema  # SCHEMA_0018 / SCHEMA_PRE_0018; None: not known yet (detect() at the first contact)
        self.ids = journal.id_map(name)
        self.last_error: str | None = None
        self.sent = 0
        self.conflicts = 0
        self._conflicts: list[dict] = []
        # QA-Ops on #339: a `none_by_design` stop state Supabase refused (migration 0028 not applied), sent as
        # "missing" instead; reported once (`take_fallbacks`)
        self.stop_state_fallback = False
        self._fallbacks: list[dict] = []
        # #384: the minute row's `multi_day` column (migration 0034) not there yet: rows go without it (the journal
        # keeps the full row), reported once, and the column is tried again after MULTI_DAY_RETRY_S
        self.multi_day_fallback = False
        self._md_retry_at = 0.0
        self.clock: Callable[[], float] = time.monotonic
        # M9 1.12: the entry being refused (seq, refusals, time of the first), the poison rows not yet reported,
        # their count, and the (table, error code) pairs already found poison (rows behind one follow at once)
        self._refused: tuple[int, int, float] | None = None
        self._poisons: list[dict] = []
        self.poisons = 0
        self._poison_kinds: dict[tuple[str, str], float] = {}  # cause -> when its alarm was last queued
        self._backlog_since: float | None = None  # since when rows have been waiting without getting fewer
        self._backlog_last = 0
        self._backlog_alarmed = False
        self._lock = threading.Lock()
        self._pump_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        # Audit 6, E26-9 (#1591): the engine's lease (`engine/lease.EngineLease`), when the engine wires it. Rows go
        # out only while it is proved (`ok`); once it is lost, only inserts (engine-assigned ids: this journal's own
        # rows) go out, never an update or a natural-key upsert, which would overwrite the rows of the engine that
        # holds the lease now (run status, ledger_day, ledger_position, daily_result, a command's applied_at).
        # None: no lease (tools, tests, `--rebuild` with the engine stopped): every row, as before.
        self.lease = None
        self.skipped_after_lost = 0

    def _lease_gate(self) -> str:
        """"all", "inserts" (the lease is lost) or "hold" (held but not proved now: wait, nothing is lost)."""
        lease = self.lease
        if lease is None:
            return "all"
        if getattr(lease, "lost", False):
            return "inserts"
        return "all" if lease.ok else "hold"

    def pending(self) -> int:
        return self.journal.count(("row",), after=self.journal.cursor(self.name))

    def detect(self) -> str | None:
        """Is migration 0018 applied? Asked once, at the first answer from Supabase; the answer holds until the
        engine restarts. None while Supabase cannot be reached (then nothing is sent and the next pass asks)."""
        if self.schema is not None:
            return self.schema
        q = getattr(self.remote, "quick", None)
        r = q() if q is not None else self.remote
        try:
            r.select("ledger_day", {"select": "run_id", "limit": "1"})
            r.select("segment", {"select": "jseq", "limit": "1"})
            self.schema = SCHEMA_0018
        except Exception as e:
            if not _schema_missing(e):
                self.last_error = f"{type(e).__name__}: {e}"[:300]
                return None
            self.schema = SCHEMA_PRE_0018
            log.warning("migration 0018 is not applied: replicating to the pre-0018 tables (database ids, no "
                        "ledger_day / ledger_position) so the dashboard keeps updating. Apply "
                        "migrations/0018_m7_ledger.sql, then restart the engine to switch.")
        return self.schema

    def pump(self, max_n: int | None = None) -> int:
        with self._pump_lock:  # one pass at a time (stop() may pump while the thread finishes its pass)
            return self._pump(max_n)

    def _pump(self, max_n: int | None) -> int:
        if self.detect() is None:
            return 0
        done = 0
        while max_n is None or done < max_n:
            gate = self._lease_gate()  # E26-9: checked before every batch
            if gate == "hold":
                break
            cur = self.journal.cursor(self.name)
            todo = self.journal.entries(after=cur, kinds=("row",), limit=self.batch)
            if not todo:
                break
            for seq, _, _, op in todo:
                if gate == "inserts" and op.get("op") != "insert":
                    # the lease is another engine's: this row would overwrite its newer one. Skipped for good (the
                    # journal keeps it; `--rebuild` with this journal is the owner's explicit choice)
                    self.journal.set_cursor(self.name, seq)
                    self.skipped_after_lost += 1
                    if self.skipped_after_lost == 1:
                        log.warning("replication to %s: the lease is lost, so only this journal's own inserts are "
                                    "sent; updates and upserts are skipped (the other engine's rows stand)", self.name)
                    continue
                try:
                    self._send(seq, op)
                except Exception as e:
                    if not self._poison(seq, op, e):
                        if self.last_error is None:
                            log.warning("replication to %s paused at entry %d: %s", self.name, seq, str(e)[:200])
                        self.last_error = f"{type(e).__name__}: {e}"[:300]
                        return done
                self.journal.set_cursor(self.name, seq)
                done += 1
                self.sent += 1
                if max_n is not None and done >= max_n:
                    break
        if self.last_error is not None and done:
            log.info("replication to %s resumed", self.name)
            self.last_error = None
        return done

    def _poison(self, seq: int, op: dict, err: Exception) -> bool:
        """M9 1.12 (#437): is this entry poison, i.e. refused by Supabase for what the row is, again and again? Then
        it is journalled (`replica_poison`, with the row), queued for the engine's alarm (`take_poisons`) and
        skipped, and the rows behind it go out. The journal keeps the row; Supabase lacks it until the cause is
        fixed and the journal is sent again (`--rebuild`, docs/ops/ledger.md). An outage, a 5xx answer or a refused
        key is never poison: replication waits, as before."""
        code = _refusal(err)
        if code is None:
            self._refused = None
            return False
        t, now = str(op.get("table")), self.clock()
        n, first = (self._refused[1] + 1, self._refused[2]) if self._refused and self._refused[0] == seq else (1, now)
        self._refused = (seq, n, first)
        last = self._poison_kinds.get((t, code))
        known = last is not None  # the same refusal of the same table was poison before: no second wait
        if not known and (n < POISON_AFTER_N or now - first < POISON_AFTER_S):
            return False
        part = "row" if op.get("op") in ("insert", "upsert") else "values"
        p = {"seq": seq, "table": t, "op": op.get("op"), "error": str(err)[:300], "code": code, "attempts": n,
             "first_of_its_kind": not known, part: op.get(part), **({"match": op["match"]} if "match" in op else {}),
             "action": "Supabase lacks this row; fix the cause (a migration not applied, a constraint), then "
                       "send the journal again with the engine stopped: python -m kaibot.engine.journal --rebuild"}
        self.journal.append("replica_poison", p)
        with self._lock:
            self.poisons += 1
            # one alarm per cause, not one per row; again when rows are still being skipped an hour later (the
            # engine runs for days: a skipped row must not go unannounced because its cause was named on Monday)
            if last is None or now - last >= POISON_REALARM_S:
                self._poisons.append(p)
                self._poison_kinds[(t, code)] = now
        self._refused = None
        log.error("replica poison in %s at entry %d (%s): skipped after %d refusals; the journal holds the row",
                  t, seq, str(err)[:160], n)
        return True

    def take_poisons(self) -> list[dict]:
        """Poison rows since the last call, the first of each cause (the engine turns each into a `replica_poison`
        event and a halt row)."""
        with self._lock:
            out, self._poisons[:] = list(self._poisons), []
        return out

    def backlog_alarm(self) -> dict | None:
        """M9 1.12: called once per engine loop. Rows have been waiting, and were not fewer at any look, for
        BACKLOG_ALARM_S: the alarm, once per stall (None otherwise). A backlog that is being worked off, however
        large, is not one; it re-arms as soon as the backlog shrinks or clears."""
        p, now = self.pending(), self.clock()
        with self._lock:
            if p == 0:
                self._backlog_since, self._backlog_alarmed = None, False
            elif self._backlog_since is None or p < self._backlog_last:
                self._backlog_since, self._backlog_alarmed = now, False
            self._backlog_last = p
            if p == 0 or self._backlog_alarmed or now - self._backlog_since < BACKLOG_ALARM_S:
                return None
            self._backlog_alarmed = True
            return {"pending": p, "minutes": round((now - self._backlog_since) / 60, 1),
                    "cursor": self.journal.cursor(self.name), "error": self.last_error,
                    "action": "Supabase is behind the journal: the dashboard and the dead-man's book are stale; "
                              "trading goes on from the journal"}

    def rebuild(self) -> int:
        """Send the whole journal again: inserts are idempotent, updates are not ordered against newer rows. So only
        into an empty project, or with the journal that wrote the newest rows (after the start check or an adopt):
        replaying an older file's `update` entries reverts newer values in Supabase (#165 N4). Needs 0018."""
        if self.detect() == SCHEMA_PRE_0018:
            raise RuntimeError("rebuild needs migration 0018 (without jseq a second send duplicates rows): "
                               "apply migrations/0018_m7_ledger.sql first")
        self.journal.set_cursor(self.name, 0)
        return self.pump()

    def start(self, every_s: float = 2.0) -> None:
        def loop():
            while not self._stop.is_set():
                try:
                    self.pump()
                except Exception as e:  # #496: e.g. an entry that fails its checksum: not sent, and said so
                    self.last_error = f"{type(e).__name__}: {e}"[:300]
                self._stop.wait(every_s)

        self._thread = threading.Thread(target=loop, name="journal-replicator", daemon=True)
        self._thread.start()

    def stop(self, flush_s: float = 10.0) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(flush_s)
        t0 = time.monotonic()
        while time.monotonic() - t0 < flush_s and self.pump(self.batch):
            pass

    def status(self) -> dict:
        return {"cursor": self.journal.cursor(self.name), "last_seq": self.journal.last_seq(),
                "pending": self.pending(), "error": self.last_error, "schema": self.schema,
                "conflicts": self.conflicts, "poisons": self.poisons, "backlog_alarm": self._backlog_alarmed,
                "journal": self.journal.journal_id,
                "stop_state_fallback": self.stop_state_fallback, "multi_day_fallback": self.multi_day_fallback}

    def _db_id(self, table: str, v):
        return self.ids.get((table, v), v) if isinstance(v, int) else v

    def _translate(self, op: dict) -> dict:
        """References to rows the database numbered itself (sent before 0018) take the database's id."""
        if not self.ids:
            return op
        op = dict(op)

        def fks(d: dict) -> dict:
            return {k: self._db_id(FK_COLUMNS[k], v) if k in FK_COLUMNS else v for k, v in d.items()}

        if op["op"] in ("insert", "upsert"):
            op["row"] = fks(op["row"])
        else:
            m = fks(op["match"])
            if op["table"] in ID_TABLES and "id" in m:
                m["id"] = self._db_id(op["table"], m["id"])
            op["match"], op["values"] = m, fks(op["values"])
        return op

    def _send(self, seq: int, op: dict) -> None:
        t = op["table"]
        op = self._translate(op)
        if self.schema != SCHEMA_PRE_0018:
            return self._send_0018(seq, op)
        if t in LEDGER_TABLES:  # no such tables before 0018: the ledger stays in the journal
            return None
        if op["op"] != "insert":
            return send(self.remote, self.journal.jseq(seq), op)
        row = dict(op["row"])
        if t == "ledger":  # #384: no `multi_day` column before 0034 (and none on a pre-0018 database)
            row.pop("multi_day", None)
        eid = row.pop("id", None)
        if t in ID_TABLES and (t, eid) in self.ids:  # sent already
            return None
        try:
            out = self.remote.insert(t, row, returning=t in ID_TABLES)
        except Exception as e:
            if not _duplicate(e):
                raise
            # sent before, the answer was lost (B2): the row with that natural key is ours if it matches
            out = self._settle(seq, t, row, e, NATURAL_KEYS.get(t))
            if out is None:
                return None
        if t not in ID_TABLES:
            return None
        out = out[0] if isinstance(out, list) else out
        if not out or out.get("id") is None:
            raise RuntimeError(f"insert into {t} returned no id")
        self.journal.map_id(self.name, t, eid, out["id"])
        self.ids[(t, eid)] = int(out["id"])
        return None

    def _send_0018(self, seq: int, op: dict) -> None:
        t = op["table"]
        if op["op"] != "insert":
            try:
                return send(self.remote, self.journal.jseq(seq), op)
            except Exception as e:
                alt = _stop_state_missing(op, e)
                if alt is None:
                    raise
                send(self.remote, self.journal.jseq(seq), alt)
                self._fell_back(seq, e)
                return None
        row = _row_0018(t, op["row"], self.journal.jseq(seq))
        if t == "ledger" and "multi_day" in row and self.clock() < self._md_retry_at:
            row = {k: v for k, v in row.items() if k != "multi_day"}
        try:
            self.remote.insert(t, row, returning=False)
        except Exception as e:
            if t == "ledger" and "multi_day" in row and _schema_missing(e) and "multi_day" in str(e):
                return self._without_multi_day(seq, t, row, e)
            if not _duplicate(e):
                raise
            keys = ("id",) if t in ID_TABLES else ("jseq",) if t in JSEQ_TABLES else NATURAL_KEYS.get(t)
            self._settle(seq, t, row, e, keys)
        if t == "ledger" and "multi_day" in row and self.multi_day_fallback:
            self._multi_day_back(seq)
        return None

    def _multi_day_back(self, seq: int) -> None:
        """QA on #410: a minute row went WITH `multi_day` (migration 0034 applied): the fallback is over, so the
        status flag clears. Supabase took the row (or holds it already, a duplicate), so the column exists. Should the
        column go missing again, `_without_multi_day` reports it again."""
        with self._lock:
            self.multi_day_fallback = False
        log.info("Supabase takes ledger.multi_day again (from entry %d): minute rows carry the multi-day marks", seq)

    def _settle(self, seq: int, t: str, row: dict, err: Exception, keys) -> dict | None:
        """A "duplicate key" answer: read the stored row by the key that clashed. The same row: sent before, done.
        Another row (or none to be found): a conflict, recorded and reported (`take_conflicts`), and replication
        goes on, never stuck on one entry. Returns the stored row (an ID table maps its id to it either way: other
        rows point at the row the broker knows by that key)."""
        cols = _clash_columns(err) or tuple(keys or ())
        stored = None
        if cols and all(c in row for c in cols):
            got = self.remote.select(t, {**{c: _eq_filter(row[c]) for c in cols}, "limit": "1"})
            stored = got[0] if got else None
        if stored is not None and same_row(row, stored):
            return stored
        c = {"seq": seq, "table": t, "key": {c: row.get(c) for c in cols},
             "reason": "a different row holds this key" if stored is not None else "duplicate key, row not found",
             "sent": row, "stored": stored, "error": str(err)[:200]}
        self.journal.append("replica_conflict", c)
        with self._lock:
            self._conflicts.append(c)
            self.conflicts += 1
        log.error("replica conflict in %s at entry %d (%s): kept going; the journal holds the engine's row",
                  t, seq, c["reason"])
        return stored

    def _fell_back(self, seq: int, err: Exception) -> None:
        if self.stop_state_fallback:
            return
        f = {"seq": seq, "table": "ledger_position", "error": str(err)[:200],
             "action": "apply migrations/0028_stop_none_by_design.sql; until then Supabase's rows say 'missing'"}
        self.journal.append("replica_fallback", f)
        with self._lock:
            self.stop_state_fallback = True
            self._fallbacks.append(f)
        log.warning("Supabase refused stop_state 'none_by_design' (migration 0028 not applied): sent as 'missing'")

    def _without_multi_day(self, seq: int, t: str, row: dict, err: Exception) -> None:
        """#384: Supabase has no `ledger.multi_day` column yet (migration 0034 not applied): the row goes without it,
        the column is tried again in an hour, and the first time is reported (`take_fallbacks`). `cash` and every
        other column are right either way; only the per-position marks wait for the apply."""
        row = {k: v for k, v in row.items() if k != "multi_day"}
        self._md_retry_at = self.clock() + MULTI_DAY_RETRY_S
        try:
            self.remote.insert(t, row, returning=False)
        except Exception as e:
            if not _duplicate(e):
                raise
            self._settle(seq, t, row, e, NATURAL_KEYS.get(t))
        if not self.multi_day_fallback:
            f = {"seq": seq, "table": "ledger", "error": str(err)[:200], "event": "multi_day_column_missing",
                 "action": "apply migrations/0034_ledger_multi_day.sql; until then the minute rows go without "
                           "multi_day (retried hourly, no restart needed)"}
            self.journal.append("replica_fallback", f)
            with self._lock:
                self.multi_day_fallback = True
                self._fallbacks.append(f)
            log.warning("Supabase has no ledger.multi_day column (migration 0034 not applied): rows sent without it")
        return None

    def take_fallbacks(self) -> list[dict]:
        """QA-Ops on #339: stop-state fallbacks since the last call (the engine turns each into an event)."""
        with self._lock:
            out, self._fallbacks[:] = list(self._fallbacks), []
        return out

    def take_conflicts(self) -> list[dict]:
        """Conflicts since the last call (the engine turns each into a `replica_conflict` event and a halt row)."""
        with self._lock:
            out, self._conflicts[:] = list(self._conflicts), []
        return out


NATURAL_KEYS = {  # the unique keys of tables without an engine id or jseq (migrations 0001, 0008, 0010, 0018)
    "ledger": ("run_id", "ts"), "order": ("client_order_id",), "room_session": ("signal_id",),
    "gate_random": ("run_id", "session", "strategy"), "daily_result": ("run_id", "session"),
    "command": ("idempotency_key",), "ledger_day": ("run_id", "session"),
    "ledger_position": ("run_id", "session", "strategy", "symbol"),
}


def _row_0018(t: str, row: dict, jseq: int) -> dict:
    row = dict(row)
    if t not in ID_TABLES:
        row.pop("id", None)
    if t in JSEQ_TABLES:
        row["jseq"] = jseq
    return row


def _clash_columns(e: Exception) -> tuple[str, ...]:
    """Postgres names the key in a duplicate: `Key (run_id, ts)=(...) already exists.`"""
    m = re.search(r"Key \(([^)]*)\)=", str(e))
    return tuple(c.strip().strip('"') for c in m.group(1).split(",")) if m else ()


def _eq_filter(v) -> str:
    return "is.null" if v is None else f"eq.{_s(v)}"


def same_row(sent: dict, stored: dict) -> bool:
    """Is the stored row the one sent? Every column sent, as Postgres gives it back: floats to the cent (numeric
    columns round), integers (ids, references, jseq) exactly, times as instants, JSON by value. Columns the database
    fills itself are not compared."""
    return all(_same(v, stored.get(k)) for k, v in sent.items() if k != "id" or "id" in stored)


def _same(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, bool) or isinstance(b, bool):
        return str(a).lower() == str(b).lower()
    if isinstance(a, float) or (isinstance(b, float) and not isinstance(a, int)):
        try:  # the engine sent a float (a price, money): numeric columns round it to the cent
            x, y = float(a), float(b)
        except (TypeError, ValueError):
            return False
        return abs(x - y) <= 0.005 + 1e-9 * max(abs(x), abs(y))
    if isinstance(a, int) or isinstance(b, int):  # ids, FKs, jseq, counts: never rounded, so exact (#165 N1)
        try:
            return Decimal(str(a)) == Decimal(str(b))
        except InvalidOperation:
            return False
    if isinstance(a, dict) and isinstance(b, dict):
        return all(_same(a.get(k), b.get(k)) for k in set(a) | set(b))
    if isinstance(a, list | tuple) and isinstance(b, list | tuple):
        return len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b, strict=True))
    if str(a) == str(b):
        return True
    try:
        return datetime.fromisoformat(str(a)) == datetime.fromisoformat(str(b))
    except ValueError:
        return False


def _schema_missing(e: Exception) -> bool:
    """PostgREST's answers for a table or column that does not exist (as opposed to Supabase being down)."""
    text = str(e)
    return any(c in text for c in ("PGRST205", "PGRST204", "42P01", "42703", "does not exist", "Could not find"))


def _duplicate(e: Exception) -> bool:
    """A unique violation only (23505). PostgREST answers 409 for a foreign-key violation (23503) too: that is a
    real error, so replication pauses on the entry and retries it, it is never dropped as a conflict (#165 N2).
    M9 1.12: if it is still refused after POISON_AFTER_N passes over POISON_AFTER_S it is poison (`_poison`):
    journalled, reported and skipped, so the rows behind it are not held for ever."""
    text = str(e)
    return "23505" in text or "duplicate key" in text


def _refusal(e: Exception) -> str | None:
    """M9 1.12: Supabase answered and refused THIS row (a constraint, a type, a column or table it does not have, a
    foreign key): the Postgres or PostgREST error code. None for everything that says nothing about the row: no
    answer, 5xx, 401 / 403 (the key: every row would be dropped), 408, 429.

    QA-Ops (#516): and None for a 4xx that is about the database or the gateway, not the row, because it refuses
    EVERY row and the whole backlog would be skipped two minutes into it: an answer without a database code (a
    proxy's 400 / 404, a quota's 402), a database in read-only mode (25006, HTTP 405: Supabase does that when the
    disk is full), a lock or a serialization failure (55xxx, 40xxx), a schema PostgREST does not expose
    (PGRST106). Only these are a row's own fault (`_ROW_CODES`): bad data (22xxx), a constraint (23xxx), a column,
    table, type or function the database does not have (42703, 42P01, 42804, 42883; PGRST204, PGRST205), a body
    PostgREST cannot read (PGRST102). Anything else waits, as before, and the backlog alarm says so."""
    m = re.search(r"-> (\d{3}):", str(e))
    if not m or not 400 <= int(m.group(1)) < 500 or int(m.group(1)) in (401, 403, 408, 429):
        return None
    c = re.search(r'"code"\s*:\s*"([A-Za-z0-9]+)"', str(e))
    return c.group(1) if c and _ROW_CODES.fullmatch(c.group(1)) else None


_ROW_CODES = re.compile(r"(22|23)[0-9A-Z]{3}|42(703|P01|804|883)|PGRST(102|204|205)")


def _stop_state_missing(op: dict, err: Exception) -> dict | None:
    """QA-Ops on #339: a `ledger_position` write with stop_state `none_by_design` that Supabase refused by its check
    constraint (23514: migration 0028 not applied) as the same write with "missing", the value before 0028; else
    None (any other refusal stays an error and pauses replication, as before)."""
    if op.get("table") != "ledger_position":
        return None
    msg = str(err)
    if "23514" not in msg or "stop_state" not in msg:
        return None
    part = "row" if op["op"] in ("insert", "upsert") else "values"
    if (op.get(part) or {}).get("stop_state") != "none_by_design":
        return None
    return {**op, part: {**op[part], "stop_state": "missing"}}


def send(remote, jseq: int, op: dict) -> None:
    """Updates and upserts (idempotent as they are), and inserts outside a Replicator (no duplicate handling)."""
    t, kind = op["table"], op["op"]
    if kind == "insert":
        remote.insert(t, _row_0018(t, op["row"], jseq), returning=False)
    elif kind == "update":
        remote.update(t, op["match"], op["values"])
    elif kind == "upsert":
        remote.upsert(t, op["row"], op["on_conflict"])


# ---------------------------------------------------------------- command line
def main(argv: list[str] | None = None) -> int:
    """`python -m kaibot.engine.journal --status | --rebuild` (never while an engine runs on the same file)."""
    ap = argparse.ArgumentParser(description="the engine's local journal")
    ap.add_argument("--path", type=Path, default=None)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--reseal", action="store_true",
                    help="#496: accept the entries an older release wrote without a checksum (after a roll-back) "
                         "and move the cut-over past them; an entry whose checksum is wrong is never accepted")
    ap.add_argument("--reindex", action="store_true",
                    help="#543: rebuild the journal's indexes from its entries after `the journal file is damaged "
                         "(... index ...)`, then check it again; never with the engine running, never accepts a "
                         "changed entry")
    ap.add_argument("--rebuild", action="store_true",
                    help="send every row to Supabase again: only into an empty project or from the newest journal "
                         "(an older file's updates revert newer values; never after restoring a backup)")
    a = ap.parse_args(argv)
    if a.reindex and a.path is not None:  # #543: a local repair, no settings or Supabase needed
        return _reindex(a.path)
    from kaibot.engine.config import Settings
    from kaibot.engine.store import Store

    s = Settings.from_env()
    if a.reindex:
        return _reindex(journal_path(s.data_dir))
    try:
        j = Journal(a.path or journal_path(s.data_dir), verify=not a.reseal)
        if a.reseal:
            print(json.dumps(j.reseal()))
            return 0
    except JournalCorrupt as e:
        print(str(e), file=sys.stderr)
        return 2
    rep = Replicator(j, Store(s.supabase_url, s.supabase_service_key))
    if a.rebuild:
        try:
            print(json.dumps({"sent": rep.rebuild(), **rep.status()}))
        except RuntimeError as e:
            print(str(e), file=sys.stderr)
            return 2
    else:
        print(json.dumps(rep.status()))
    return 0


def _reindex(path: Path) -> int:
    """#543: open without the check (it would refuse the file), rebuild the indexes, check everything."""
    j = None
    try:
        j = Journal(path, verify=False)
        print(json.dumps(j.reindex()))
        return 0
    except (JournalCorrupt, sqlite3.DatabaseError) as e:
        print(str(e), file=sys.stderr)
        return 2
    finally:
        if j is not None:
            j.close()


def journal_path(data_dir: Path) -> Path:
    return Path(data_dir) / "journal.sqlite"


if __name__ == "__main__":
    sys.exit(main())
