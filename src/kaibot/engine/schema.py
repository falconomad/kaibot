"""The database schema this code needs (#1145; final platforms audit G1).

`REQUIRED_MIGRATION` is the highest migration number (migrations/NNNN_*.sql) the engine, the watchdog and the SQL
dead-man of this commit rely on. Raise it in the same PR as the code that starts to need a newer migration. The
release workflow reads it at the candidate commit and writes `required-migration: NNNN` into the tag; the Mac's
auto-release job (scripts/auto_release.py) skips a tag whose number is above production's level, read through
`public.kb_schema_level()` (migration 0066); `python -m kaibot.engine --check` shows the same comparison.

103 (audit 8 O8-8, #2045): `engine/run_profile.py` calls 0103's `kb_engine_run_profile`. It said 66 until 23 Dec 2026,
so the gate held nothing back. tests/unit/test_required_migration.py compares the number with what the engine calls.

The release workflow reads the line below with a regular expression (no checkout): keep it one plain integer.
"""

from __future__ import annotations

REQUIRED_MIGRATION = 103


def schema_state(level: int | None, required: int = REQUIRED_MIGRATION) -> dict:
    """--check's line: production's level against what this code needs. Raises when the level is known and too low
    (a FAILED line); an unknown level (0066 not applied, or no numbered history row) is reported, not failed."""
    if level is None:
        return {"required": required, "production": "unknown (apply migration 0066: public.kb_schema_level)"}
    if level < required:
        raise RuntimeError(f"production's schema is at {level:04d}, this code needs {required:04d}: "
                           "apply the pending migrations first (docs/ops/migrations_pending.md)")
    return {"required": required, "production": level, "ok": True}
