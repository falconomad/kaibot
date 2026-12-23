"""#1145 (final platforms audit G1): the engine declares the highest migration it needs, the release workflow writes
it into the tag, and `--check` compares it with production's schema level (`public.kb_schema_level()`, 0066)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from kaibot.engine import schema
from kaibot.engine.store import Store, StoreError

ROOT = Path(__file__).resolve().parents[2]


def test_the_required_migration_is_a_migration_of_this_commit():
    numbers = [int(p.name[:4]) for p in (ROOT / "migrations").glob("[0-9][0-9][0-9][0-9]_*.sql")]
    assert 1 <= schema.REQUIRED_MIGRATION <= max(numbers)


def test_the_release_workflow_reads_the_constant_and_writes_it_into_the_tag():
    wf = (ROOT / ".github/workflows/release.yml").read_text()
    assert "contents/src/kaibot/engine/schema.py?ref=$sha" in wf
    assert "required-migration: $required" in wf
    # the workflow's sed pattern, as a Python regex: exactly one plain integer line in schema.py
    lines = re.findall(r"^REQUIRED_MIGRATION = ([0-9]{1,4})\s*$", (ROOT / "src/kaibot/engine/schema.py").read_text(),
                       re.M)
    assert lines == [str(schema.REQUIRED_MIGRATION)]


def test_check_reports_the_level_and_fails_when_production_is_behind():
    assert schema.schema_state(64, 63) == {"required": 63, "production": 64, "ok": True}
    assert "unknown" in schema.schema_state(None, 63)["production"]
    with pytest.raises(RuntimeError, match="at 0062, this code needs 0063"):
        schema.schema_state(62, 63)


def test_the_store_reads_the_level_from_the_public_schema(monkeypatch):
    s = Store("https://example.invalid", "k")
    seen = {}

    def call(self, method, path, params=None, body=None, **kw):
        seen.update(method=method, path=path, profile=self.h["Accept-Profile"])
        return 64

    monkeypatch.setattr(Store, "_call", call)
    assert s.schema_level() == 64
    assert seen == {"method": "POST", "path": "rpc/kb_schema_level", "profile": "public"}
    assert s.h["Accept-Profile"] == "kaibot"  # the store's own calls stay on kaibot

    def missing(self, *a, **kw):
        raise StoreError("POST rpc/kb_schema_level -> 404: PGRST202 Could not find the function")

    monkeypatch.setattr(Store, "_call", missing)
    assert s.schema_level() is None


def test_the_number_covers_every_database_function_the_engine_calls():
    """Audit 8 O8-8 (#2045): 0103's function was called while the number still said 66, so the release gate was inert."""
    first: dict[str, int] = {}
    for f in sorted((ROOT / "migrations").glob("[0-9]*.sql")):
        for name in re.findall(r"create (?:or replace )?function\s+public\.(kb_\w+)", f.read_text(), re.I):
            first.setdefault(name, int(f.name[:4]))
    calls: dict[str, str] = {}
    for folder in ("engine", "risk", "broker"):
        for f in sorted((ROOT / "src/kaibot" / folder).rglob("*.py")):
            for name in re.findall(r"""["'](kb_\w+)["']""", f.read_text()):
                calls.setdefault(name, f.name)
    need = {n: first[n] for n in calls if n in first}
    assert need.get("kb_engine_run_profile") == 103  # the scan sees the calls
    late = {n: (m, calls[n]) for n, m in need.items() if m > schema.REQUIRED_MIGRATION}
    assert not late, f"raise REQUIRED_MIGRATION (src/kaibot/engine/schema.py): {late}"
