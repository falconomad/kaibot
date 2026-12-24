# Drill records

One file per drill run on the Mac, named `YYYY-MM-DD-<drill>.md` (for example `2026-12-01-restore.md`). Each holds
the block the drill printed, unedited. A FAILED drill is recorded too.

- Restore drill: `scripts/restore_drill.sh ... --record <file>` writes the file
  ([backup_restore.md](../backup_restore.md#the-drill-record)). Monthly, and after any change to the backup.
- Outage and fail-safe drills: [drills.md](../drills.md).

The owner runs a drill and sends the file to Product, who commits it here. No record is written by CI or by an
agent: a record says what happened on the Mac.

The first restore drill passed on 24 December 2026 ([record](2026-12-24-restore.md)). The owner's steps:
[backup_restore.md](../backup_restore.md#the-owners-restore-drill-audit-6-o-4-1552). A monthly workflow
(`restore-drill-age.yml`) opens an issue while the newest record is missing or older than 35 days.
