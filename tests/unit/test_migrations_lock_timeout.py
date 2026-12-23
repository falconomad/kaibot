"""Audit 8 O8-9 (#2040): a migration that locks a table it did not make gives up after a few seconds.

`alter table`, a plain `create index`, a new trigger or a foreign key waits for its lock behind any long reader, and
every later read of that table then waits behind the migration: the engine and the dashboard would stand still. With
`lock_timeout` the file fails, changes nothing, and is run again."""

from __future__ import annotations

import re
from pathlib import Path

MIG = Path(__file__).resolve().parents[2] / "migrations"
FIRST = "0103"  # the older ones are applied and never run again
T = r"(kaibot\.\w+)"
LOCKS = (rf"^\s*alter table (?:if exists )?(?:only )?{T}", rf"\bcreate (?:unique )?index (?:if not exists )?\w+ on {T}",
         rf"\bcreate (?:or replace )?(?:constraint )?trigger \w+ [^;]*? on {T}",
         rf"\bdrop trigger (?:if exists )?\w+ on {T}", rf"\breferences {T}")


def locked(sql: str) -> set[str]:
    """The tables a file locks and did not create itself."""
    s = re.sub(r"--[^\n]*", "", sql.lower())
    own = set(re.findall(rf"\bcreate table (?:if not exists )?{T}", s))
    return {t for p in LOCKS for t in re.findall(p, s, re.M)} - own


def missing(files) -> dict[str, set[str]]:
    out = {}
    for f in files:
        s = re.sub(r"--[^\n]*", "", f.read_text().lower())
        first = re.search(r"^set local lock_timeout = '[1-9]\d?s';", s, re.M)
        if f.name[:4] >= FIRST and locked(s) and not (first and first.start() < s.index("create ")):
            out[f.name] = locked(s)
    return out


def test_a_migration_that_locks_a_table_in_use_has_a_lock_timeout():
    assert missing(sorted(MIG.glob("0*.sql"))) == {}


def test_what_counts_as_locking():
    (f,) = MIG.glob("0103_*.sql")
    assert locked(f.read_text()) == {"kaibot.run"}
    own = "create table kaibot.a (x int);\nalter table kaibot.a add y int; create index i on kaibot.a (x);"
    assert locked(own) == set()
    trg = "create or replace trigger t after update of x on kaibot.command\n for each row"
    assert locked(trg) == {"kaibot.command"}
