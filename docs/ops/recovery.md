# Recovery objectives and the restore path (audit 4 O-8, #1257)

How much may be lost and how long each part may be away, what restores it, and what is not covered yet. Written by
QA-Ops on 12 Dec 2026 from what the repository and the runbooks provide today; **the numbers are a proposal until
the owner confirms them** (one line in the "Owner decisions" list below). Backups and the drill itself:
[backup_restore.md](backup_restore.md). Moving hosts: [cloud_move.md](cloud_move.md).

## The objectives

RPO: how much recorded history may be lost. RTO: how long the part may be away before it is back. "Paper" holds
throughout: what is at stake is the record and the track record, not money.

| Part | RPO (may lose) | RTO (back within) | Why this number | What gives it today |
|---|---|---|---|---|
| Open positions and their protection | nothing (the shares are at the broker) | as the engine's, next row | without the engine the watchdog and the SQL dead-man cancel open buys and raise the alarm. **Nothing sells or stops the held shares until the engine is back**: today's rule has no stop, so no fail-safe places one (#1867, #2089) | `kaibot.engine.watchdog`, the dead-man ([failsafe.md](failsafe.md)); a stop at the broker only for a rule that has one |
| The engine process | n/a | before the next send window (15:50 ET), at most **one trading day** | the engine acts once a day in the send window; a missed day is a missed day, not a loss | launchd restart after 60 s, the morning start, `service.sh`; on the VM the units in [linux/](linux/README.md) |
| The engine's journal (`data/live/journal.sqlite`) and `engine_holder_id` | **24 hours** (the last nightly backup) | **4 hours** (restore and verify before a start) | everything the journal holds since the backup is also in Supabase (ledger, orders) and at the broker; a start refuses a journal older than the one last used (exit 4) | `scripts/backup_local.sh` nightly, off-box copy; `restore_drill.sh` proves it opens |
| The Supabase database (ledger, trades, runs, settings) | **24 hours** (the last nightly dump) | **1 day** to a new project (the parts of the archive loaded in order; keys, dashboard and functions pointed at it by hand) | the free plan keeps no backup; the lease puts Supabase before every buy, so buys stop while it is away | the nightly `pg_dump` in the backup (#889); nothing else |
| The trial registry (`runner/data/trials.jsonl`, `data/trials.jsonl`) | **24 hours** | 1 day | append-only; the restore drill checks the restored file is the start of the live one | nightly archive (#890); mirror to Supabase in #1246 |
| The hold-out access log, the new-listing watch, the earnings calendar's snapshots and the other records that cannot be fetched again | **24 hours** | 1 day | without the log a used-up opening is allowed again; a night of the watch cannot be collected later | nightly archive since the first release with R9-ENGINE-1; the drill checks them. Older archives lack them |
| The release in use | nothing | 30 minutes | tags live on GitHub; the pin is one file | `data/RELEASE`, `release.sh <tag>` |
| Secrets | nothing (a second copy) | 1 hour | never in a backup | [backup_restore.md](backup_restore.md#secrets-a-second-copy-off-the-mac) |

## Single points (what one failure takes down)

| Single point | Covered by | Gap |
|---|---|---|
| One Mac on home power and internet | dead-man (pg_cron) and watchdog; Healthchecks alarms | the engine is away until someone acts (RTO above) |
| One Supabase project, free plan, in `eu-central-1` | nothing for buys (the lease); the nightly dump | the dump is the only copy; the free plan pauses an idle project |
| GitHub's scheduler (soak, release, the outside watcher) | the Mac's own Healthchecks pings | runs start hours late (O-5, #1254) |
| One person who can act on an alarm | none | no on-call or escalation rule (O-15, #1271) |

## The restore path, in order

1. **Engine gone, disk fine:** start it again (`./scripts/service.sh restart`). Nothing to restore.
2. **Mac's disk lost:** new machine, the checkout at the pinned release, secrets from their second copy, then the
   newest archive: `./scripts/restore_drill.sh --archive <file> --keep --into ~/kaibot-restore` (it verifies the
   journal with the engine's own checks), copy its `data/` into the new checkout, start. Every step:
   [backup_restore.md](backup_restore.md#the-drill-record), "A real restore". If the Mac still traded after that backup,
   even the newest archive is older than Supabase and the start refuses its journal (exit 4). That is right: move
   `journal.sqlite` aside and follow [ledger.md](ledger.md#taking-over-standby-new-machine-restore), "Taking over".
3. **Supabase project lost or damaged:** a new project, then every part of the newest archive in the order of
   [backup_restore.md](backup_restore.md#the-owners-restore-drill-audit-6-o-4-1552), "A real database restore": accounts,
   dump, **at once the rights and the guards**, Vault, scheduled jobs. Then point the engine's `.env` and the dashboard
   at it. Without a dump there is nothing to load: the history is gone and the engine starts on an empty ledger.
   **Restore the sign-in part (`auth.users`) before the pg_cron jobs.** Without it the first run of
   `kaibot.agreement_purge` (0123) would mark every agreement record as "account deleted" and remove unconfirmed ones.
4. Every restore is recorded in `docs/ops/drill_records/` (a drill) or `docs/ops/incidents/` (a real one).

## Proven so far

The restore drill of **24 December 2026 passed** ([record](drill_records/2026-12-24-restore.md)): the encrypted off-box
copy was opened with the owner's key, the engine's journal and both trial registries checked, and the database dump
loaded into a scratch Postgres with its accounts, rights, Vault secrets and scheduled jobs.

Not proven yet:
- the guards part (sign-up by invite only, who gets live prices): it was added after that drill, so the next one is the
  first to check it ([backup_restore.md](backup_restore.md));
- the times above: the drill opens and checks the parts. Nobody has yet moved the engine to a new machine or the
  database to a new Supabase project, so no "back within" has been measured.

## Owner decisions (not for agents)

- [ ] Confirm or change the objectives above (one reply on #1257 is enough).
- [x] (the drill of 24 Dec 2026 loaded one) Set up the nightly database dump (#889, [migrations_pending.md](migrations_pending.md) "One-time setup"), or
  choose Supabase's paid plan, which adds daily backups kept seven days (about 25 dollars a month: money, the
  owner's decision). The dump is set up; the paid plan stays an option.
- [x] Run the restore drill once and send the record (`./scripts/restore_drill.sh --record
  docs/ops/drill_records/<date>-restore.md`), then monthly: next in January 2027.
