# Backups, the off-box copy and the restore drill (audit 2 ticket 7.5, #715; audit 3 O-20, #890)

> **After the move** ([one_kaibo_folder.md](one_kaibo_folder.md), not before): `~/Projects/kaibot` below is
> `~/Library/Kaibo/engine`, and `falconomad/kaibot` is `falconomad/kaibo`. Secrets and backups stay where they are.

The second engine audit found three gaps. The backups sat on the same disk as what they protect. They left out the
research stores and the runner's `done.json`. And nobody had ever restored one. This page covers what is backed up, the
encrypted copy that leaves the Mac, the drill that proves a backup restores, and the secrets, which are never in a
backup and need a second copy of their own. How much may be lost and how long each part may be away (the recovery
objectives, audit 4 O-8): [recovery.md](recovery.md).

## What is backed up

`scripts/backup_local.sh` runs every night from the daily job (`service_run.sh daily`) and is safe to run by hand. It
writes one archive, `~/Projects/kaibot-backups/kaibot-<date>-<time>.tar.gz`, copies it encrypted off the Mac (below)
and then deletes the local archive and every older one: nothing stays on this Mac (the owner, 24 Dec 2026). Only without
an off-box copy does the local archive stay, for 5 days. `KAIBOT_BACKUP_KEEP_DAYS` keeps local archives anyway. A night without
a database dump deletes no earlier copy, here or in iCloud. Once a dump has worked (`.db-ok` in the backup folder), a
missing database setting fails the backup instead of only warning. It does
not start with less than 5 GB free (`KAIBOT_BACKUP_MIN_FREE_GB`). When the archive cannot be written (a full
disk) the backup fails and deletes no older one.

| In the archive | From | Why it matters |
|---|---|---|
| `data/live/` (the journal `journal.sqlite` copied with `sqlite3 .backup`, `engine_holder_id`, the trial log, the running release) | the engine's checkout | the engine's own record; without the holder id a restored engine starts as a stranger to its lease |
| `data/RELEASE`, `data/release_history.log` | the engine's checkout | which release ran |
| `data/fundamentals/` without `raw/` | `scripts/fetch_sec_fundamentals.py` | the point-in-time SEC store (about 996,000 rows). `raw/` is the download cache. `--build` re-reads it, and a fetch downloads it again in 3-5 minutes |
| `data/listings/`, `data/reports/`, `data/alarm/` | the engine's checkout | listings and first bars, the reports of hand runs, the market alarm's `top10.csv` (the live alarm reads this one) |
| `data/trials.jsonl` | the engine's checkout | the registry that hand runs in `~/Projects/kaibot` append to (two registries exist until O-8 is fixed; both are kept) |
| `runner/data/trials.jsonl` | `~/Projects/kaibot-runner` (`KAIBOT_RUNNER_CHECKOUT`) | **the live registry**: every runner job's trial rows since #733 (25 Nov 2026); the gate re-scores read it; it exists only on the Mac |
| `runner-old/data/trials.jsonl` | `~/Projects/kaibot-runner` in the owner's home (`~/Library/Kaibo/runner` after the move to one folder), when the runner lives elsewhere and that file is not the live registry | the registry the runner left behind when it moved to its own user (#837). The drill of 23 Dec 2026 found 893 rows there; the live registry has 537. Whether they are the rows of 9 Dec that decision 18 section 13 calls lost is a question for Product: see [below](#the-893-rows). Kept once and then gone from both places: every backup ends with a WARNING (exit 3) until it is back, or until `~/Projects/kaibot-backups/.runner-old-kept` is deleted on purpose |
| `runner/data/reports/`, `runner/data/alarm/`, `runner/data/fundamentals/` without `raw/` | the runner's checkout | what the runner's jobs write: every results report since #733, its alarm files, its SEC store |
| `runner/data/runner/done.json` | the runner's checkout | if it is lost, every queued job runs again |
| `data/holdout_access.jsonl`, `runner/data/holdout_access.jsonl`, `runner-old/data/holdout_access.jsonl` | the engine's checkout, the runner's, and the runner's old one in the owner's home | the count of hold-out reads ([holdout.md](holdout.md)). If it is lost, the count starts at zero and a used-up opening is allowed again |
| `data/alt/` | `scripts/collect_alt.py` | the new-listing watch ([listings.md](listings.md)). A "first seen" date is the night of the collection: it cannot be collected again. Only the sources that may be used, each by its name: a new collector's folder is added to `ALT_HERE` in `backup_local.sh`. Without the SEC ticker list (downloaded again) |
| `data/earnings/calendar/` | `fetch_earnings_dates.sh --snapshot`, if that job is installed | what the earnings calendar said on each night |
| `data/databento/ledger.jsonl`, `data/daily/revisions.csv`, `data/universe/holdings_state.json` | the engine's checkout | what was spent of the one-time Databento credit (its limit counts from this file); every price the vendor changed later, with the old value; since when a stock differs from the index fund's list |
| `data/HOLD`, `data/AUTO_RELEASE_OFF`, `data/auto_release/refused` | the engine's checkout | the owner's stops, and the releases that did not start well here. They are not tried again |
| `RECORDS` | written by the backup | how many files of each record of the five rows above there were (`0`: not on this Mac). The restore drill reads it |
| `logs/`, `service-logs/` | the checkout, `~/Library/Logs/kaibot` | what happened |
| `supabase/kaibot.sql.gz` (`.gz.age` when an age key is set up) | Supabase, `pg_dump` through a libpq service (#889) | **the database's only backup**: Supabase's free plan keeps none (audit 3 O-15). Schemas `kaibot` and `public` and the migration history (`supabase_migrations.schema_migrations`), data and schema, no owners or grants |
| `supabase/guards.sql.gz` (`.gz.age` with an age key) | `scripts/backup_guards.sql`, through the same service (R2-OPS-1) | Kaibo's own triggers on `auth.users` and `auth.mfa_factors` and its policies on `realtime.messages`. They sit on tables of other schemas, so the dump does not hold them. Without them a restored database lets anyone sign up |
| `supabase/cron.sql.gz` (`.gz.age` with an age key) | `cron.job`, through the same service (audit 6 O-4, #1552) | the `kaibot*` pg_cron jobs as `cron.schedule(...)` lines (the dead-man runs on them); no secret |
| `supabase/auth.sql.gz.age`, `supabase/vault.sql.gz.age` | `auth.users` and `auth.identities`; `vault.decrypted_secrets` (#1552) | the accounts (e-mails, password hashes) and every Vault secret (the dead-man's paper pair, its Healthchecks URL), as SQL that loads into a new project. **Only age-encrypted**: when they are backed up, psql writes straight into gzip and age, so no secret touches the disk in plain (the drill is different: [below](#restore-drill)). Without an age recipients file they are left out, with a `backup: note:` line |
| `MANIFEST.sha256` | written last | the restore drill checks every file against it |

Before #890 the archive took the research stores from the engine's checkout only, where they stopped changing when
the runner moved to its own checkout (#733): the runner's trial rows and reports were in no backup (audit 3 O-20).
The folders the runner only links to (`daily/`, `bars_1m/`, ...) are the engine's and are not taken twice. Without a
runner checkout the script prints a `WARNING` line and goes on.

Since the runner is a macOS user of its own (#837), its files belong to that user. `install_runner.sh --daemon` makes
its stores (`reports/`, `alarm/`, `fundamentals/`, `trials.jsonl`, `runner/done.json`, `runner/*.log`,
`runner/logs/`) readable, never writable, by the group `kaibot-trials` (which the owner is in), with an inherited ACL
entry so the files it writes later stay readable. A file the owner still cannot read is left out of the archive:
the backup prints `backup: WARNING <n> path(s) of the runner's checkout ... cannot be read`, names them and the fix,
keeps the rest of the archive and its off-box copy, and ends with exit 3 (a Healthchecks log entry, no alarm). The
fix, once, from the engine's checkout, outside market hours (12 Dec 2026, `cp: ... done.json: Permission denied`):

```bash
sudo ./scripts/install_runner.sh --fix-perms --user kaibot-runner
```

The records from `data/holdout_access.jsonl` to `RECORDS` are in the archive since the first release with R9-ENGINE-1. They add
about 1 MB to an archive of about 405 MB, and a few MB more each year. A Mac without one of them backs up as before.
A record of the engine's own `data/` that cannot be read is left out as a runner's file is: `backup: WARNING <n>
record(s) in ... cannot be read` with the fix, the rest of the archive and its off-box copy, exit 3, and from the third
night in a row exit 1. `RECORDS` then says `unreadable`, and the restore drill of that archive fails on it.

### What is in no backup

A backup never holds a secret: every file in `~/Projects/kaibot-secrets` and the runner's `healthchecks_url` are left
out (see [Secrets](#secrets-a-second-copy-off-the-mac)). Results, trades and the ledger are in Supabase, and the
database dump below holds them. The rest is left out on purpose:

| Left out | Why |
|---|---|
| `data/live/history`, `data/daily`, `data/bars_1m`, `data/bars_1550`, `data/news`, `data/inputs`, `data/universe`, `data/earnings` (the EDGAR and Alpha Vantage files), `data/filings`, `data/spinoffs`, every `raw/` | downloaded or built again. The vendor may have changed a value since: `revisions.csv` keeps the old one |
| `data/trials/`, `data/multiday`, `data/oneshots` | calculated from the above. The daily results in `data/trials/` are also in `data/reports/`, which is backed up |
| `data/daily/actions_history/` | **cannot be fetched again**: the vendor's earlier lists of splits and dividends. No code reads them, and each is a whole table |
| `data/earnings/alphavantage/calendar/` | **cannot be fetched again**, but it is for display only and the job itself deletes it after 30 days |
| `data/databento/` except `ledger.jsonl` | bought data. Getting it again costs credit |
| `data/runner/` of the runner except `done.json`: `logs/`, `out/`, `runner.log`, the counters of failed, waiting and unsent jobs | **cannot be made again**, but the results are in `runner/data/reports/` and on GitHub. A result comment that was not sent yet is lost |
| locks, pid files, `data/ratelimit`, `data/journal_share`, `data/promotion`, launchd's job files, the auto-release copy in `~/Library/Application Support/kaibot` | written again by the jobs, `release.sh` and the install scripts |
| the marks in `~/Projects/kaibot-backups` (`.offbox-ok`, `.db-ok`, `.runner-old-kept`) | about this Mac's backups only. A new Mac warns until its first good backup |

**Code that writes a new kind of file** in one of these places: can it be fetched or made again? If not, and it is not in
git or Supabase, add it to `ONLY_HERE` in `scripts/backup_local.sh` and to the first table.

## The database dump (audit 3 O-15, #889)

Supabase's free plan keeps no backup of the database, so the nightly archive holds one. `pg_dump` runs through a
libpq service, with the password in `~/.pgpass` (mode 600), never on a command line, in a read-only transaction
(`default_transaction_read_only=on`). The service is `KAIBOT_BACKUP_PGSERVICE` or, when that is not set, the migration
record check's `KAIBOT_MIGRATIONS_PGSERVICE` (#888). The setup is in
[migrations_pending.md](migrations_pending.md) ("One-time setup"): two small files, and nothing more when that is
done. `pg_dump` comes with `brew install libpq`. It must be the server's major version or newer.
With an age recipients file, the dump is encrypted inside the archive too (`kaibot.sql.gz.age`), so the plain local
archive holds no database rows. The off-box copy is encrypted as a whole anyway.

| State | `backup_local.sh` | The daily job | Healthchecks |
|---|---|---|---|
| Set up, dump written | `backup: database dump supabase/kaibot.sql.gz ...` | as for the rest of the backup | as for the rest |
| **Not set up**: no libpq service | `backup: WARNING no database dump, not set up ...`, exit 3 | `daily job finished; WARNING: backup without off-box copy or database dump (not set up ...)` | `/log`: **no alarm** |
| Set up, the dump **fails** (no `pg_dump`, cannot connect, a `pg_dump` older than the server) | `database dump FAILED: <why>`, exit 1 (the archive and its off-box copy are still written) | `daily job FAILED: backup` | `/fail`: the alarm |
| Off on purpose (`KAIBOT_BACKUP_DB=0`) | `backup: database dump off` | nothing | nothing |

Restoring the real database (a deleted project, a wrong `delete`) is in [The owner's restore drill](#the-owners-restore-drill-audit-6-o-4-1552)
below, step "A real database restore". The drill proves every part loads, in that order.

## The encrypted off-box copy

The same archive is also encrypted and written to a folder off the Mac: iCloud Drive or an external disk. **Since
#890 this is the default, not an option.** The folder is `KAIBOT_BACKUP_OFFBOX_DIR`; when that is not set, it is
`~/Library/Mobile Documents/com~apple~CloudDocs/kaibot-backups` (iCloud Drive) if iCloud Drive is on. A plain copy
never leaves the Mac. Off-box copies are kept 10 days (`KAIBOT_BACKUP_OFFBOX_KEEP_DAYS`). The local archive is
kept only when the copy is not written.

What the nightly run does depends on whether the off-box copy is **set up**: the folder is named
(`KAIBOT_BACKUP_OFFBOX_DIR`), or iCloud Drive is on and a key exists (step 1 below).

| State | `backup_local.sh` | The daily job | Healthchecks |
|---|---|---|---|
| Set up, copy written | `off-box copy: ...`, exit 0 | `daily job finished` | `/log` ("kaibot daily job finished") |
| **Not set up**: no `KAIBOT_BACKUP_OFFBOX_DIR`, and no iCloud Drive or no key | `backup: WARNING no off-box copy, not set up: <why>`, exit 3 | `daily job finished; WARNING: backup without off-box copy (not set up ...)` | `/log` with the warning: a note in the check's log, **no alarm** |
| Set up, copy **cannot be written**: no key for a named folder, a key inside a checkout, the disk not mounted, no access | `off-box copy FAILED: <why>`, exit 1 | `daily job FAILED: backup` | `/fail` ("kaibot daily job failed: backup"): the alarm, every night until fixed |
| **Worked before, not set up now** (audit 6 O-3, #1551): `.offbox-ok` in the backup folder, then iCloud Drive signed out or the key gone | `off-box copy FAILED: it was written until <day> (to <folder>) and is not set up any more: <why>`, exit 1 | `daily job FAILED: backup` | `/fail`: the alarm. Given up on purpose: delete `~/Projects/kaibot-backups/.offbox-ok` |
| iCloud Drive **full** (`brctl quota` under two copies) or the copy reads back short | `off-box copy FAILED: iCloud Drive has N MB left ...`, exit 1 | `daily job FAILED: backup` | `/fail` |

With `HEALTHCHECKS_DAILY_URL` in the `.env` (audit 6 O-10, #1558; [always_on.md](always_on.md#alarms-free-healthchecksio))
the nightly job pings a check of its own: success only for exit 0, `/fail` for every other row above (not set up
included), and nothing on the engine's check but a `/log` line. That check stays red until the next good night,
and a night the job does not run turns it red by itself. A backup that failed runs again at the 07:45 catch-up.
The newest 3 off-box copies are never pruned by age, so copies that stopped syncing do not all age out.

Not set up is a warning, not a failure (#890 follow-up), so the alarm keeps its meaning until the owner has chosen
a folder: as merged, #890 failed every nightly backup on a Mac where nothing was set up yet, which would have rung
the alarm every night for a known, unfixed setup step. The warning is still in the log and in Healthchecks each
night: an archive on the same disk as what it protects is not a backup (audit 3 O-20). Once the folder is set up,
a copy that cannot be written is a real failure and alarms.

`./scripts/backup_local.sh --setup` prints these commands and the current state. It changes nothing.

1. **A key pair with age (recommended).** Only the **public** key stays on the Mac, so someone who reads the Mac's
   disk still cannot read the off-box copies.
   `brew install age`, then `./scripts/backup_new_key.sh` ([The backup key](#the-backup-key)). If you lose this key,
   the off-box copies and the database parts of every archive cannot be read.
   - Without age, use an openssl passphrase. The key then stays on the Mac, because it encrypts with it. Keep a
     second copy of it off the Mac too:
     `openssl rand -base64 48 > ~/Projects/kaibot-secrets/backup.pass && chmod 600 ~/Projects/kaibot-secrets/backup.pass`.
     The copy is AES-256-CBC with PBKDF2 (200,000 rounds). It has no built-in integrity check, so the drill's manifest
     check is the one that catches damage. age is used whenever its recipients file exists.
2. **The folder**: one line in `~/Projects/kaibot-secrets/.env` (without it, iCloud Drive is used when it is on and
   the key from step 1 exists). Naming the folder is what makes a failed copy an alarm. The quotes are needed because
   of the spaces:
   - iCloud Drive: `KAIBOT_BACKUP_OFFBOX_DIR="~/Library/Mobile Documents/com~apple~CloudDocs/kaibot-backups"`
   - an external disk: `KAIBOT_BACKUP_OFFBOX_DIR="/Volumes/<disk name>/kaibot-backups"` (a disk that is unplugged
     at night fails the job each night; leave it plugged in, or use iCloud Drive)
   - iCloud's free 5 GB holds about 10 copies of 400 MB, and up to 12 are there at once: too few for 10 days. Then lower
     `KAIBOT_BACKUP_OFFBOX_KEEP_DAYS`.
3. **Run it once by hand** in Terminal: `./scripts/backup_local.sh`. macOS may ask whether Terminal may use
   iCloud Drive or the disk; allow it. **Terminal's permission does not count for the
   nightly job**: a copy that works by hand can still fail every night ("Operation not permitted"; since #2042: "macOS
   does not let this job write to ..."). Allow the nightly job once: System Settings > Privacy & Security > Full Disk
   Access, press **+**, then Cmd+Shift+G, type `/bin/bash`, Open, and switch **bash** on. Test it as the job runs it,
   not from Terminal: `launchctl kickstart gui/$(id -u)/com.kaibot.daily`, then read the end of
   `~/Library/Logs/kaibot/daily.log` for `off-box copy: ...`. (It lets every bash script of your user read your files;
   an external disk needs the same.)
4. **Run the restore drill** on the encrypted copy (next section).

The settings come from the environment, else from the `.env`. `KAIBOT_BACKUP_AGE_RECIPIENTS` and
`KAIBOT_BACKUP_PASSFILE` move the key files elsewhere. The script refuses a key file, or an off-box folder, inside
the engine's checkout or the runner's.

## The backup key

age encrypts the off-box copy, and the database parts inside every archive, to a public key. Only the private key
opens them, and only the owner has it.

**`./scripts/backup_new_key.sh`** makes a new one, in Terminal, at any time (about 3 minutes; it touches no engine, data
or backup). It puts the private key on the clipboard and says where to save it in the Passwords app, empties the
clipboard, and asks for the key back from Passwords, unseen. If the clipboard cannot be emptied it stops there, because
a paste would then prove nothing. Only a key that comes back and opens a test file is
used: the public key then replaces `backup_age_recipients.txt`, and the old one is kept beside it
(`backup_age_recipients.txt.until-<date>-<time>`). Stopped at any earlier point, it changes nothing. The private key
is never in a file, an argument, the screen or the shell's history; a key pasted twice is thrown away.

- Passwords syncs through iCloud Keychain, which is end-to-end encrypted and not iCloud Drive. Look once on the
  iPhone that the entry is there: with the Mac lost, that is where the key comes from. Another password manager is as good.
- Turn off a clipboard-history app while it runs. With Handoff on, a nearby iPhone's clipboard gets the key too, until
  the script empties it.
- A new key opens new backups only. **A backup made for an older key needs that key.** Without it:

| Backup | Lost | Still readable |
|---|---|---|
| Local archive made while a recipients file was there | `supabase/kaibot.sql.gz.age`, `rights.sql.gz.age`, `guards.sql.gz.age`, `cron.sql.gz.age`, `auth.sql.gz.age`, `vault.sql.gz.age` | everything else: the journal, holder id, release, registries, reports, SEC store, listings, alarm files, the runner's state, the logs |
| Local archive from before that file | nothing (its `kaibot.sql.gz` is plain; auth and Vault were never in it) | everything |
| Off-box copy `*.tar.gz.age` | all of it | nothing |
| Off-box copy `*.tar.gz.enc` | what is `.age` inside it | the rest, with `backup.pass` |

The database itself is not touched: the next backup holds all of it again. What is lost is its older states.

**From another copy of the repository.** The engine's checkout is pinned to its release and is never changed by hand.
To use newer scripts before that release is installed, clone the repository beside it. The new-key script needs
nothing else. The backup has to be told where the engine is; without it, it refuses and prints the command. The drill
finds the engine's data and `.venv` by itself. Copy one line at a time:

```bash
git clone "$(git -C ~/Projects/kaibot remote get-url origin)" ~/Projects/kaibot-tools
cd ~/Projects/kaibot-tools
./scripts/backup_new_key.sh
KAIBOT_ENGINE_CHECKOUT=~/Projects/kaibot ./scripts/backup_local.sh
./scripts/restore_drill.sh --offbox --ask-key --record ~/Desktop/$(date +%F)-restore.md
```

Never start an engine or install a service from that folder. The nightly backup of the installed release uses the new
key from its next run by itself. Delete the folder when the release has the scripts.

### The 893 rows

`install_runner.sh --daemon` copied the old runner's state and outputs to the new user's home, not its `trials.jsonl`.
`~/Projects/kaibot-runner/data/trials.jsonl` stayed behind. Decision 18 section 13 says that the registry had 893 rows
on 9 Dec and that the ones missing since cannot be recovered. Read only, on the Mac:

```bash
shasum -a 256 ~/Projects/kaibot-runner/data/trials.jsonl
wc -c < ~/Projects/kaibot-runner/data/trials.jsonl
```

The complete registry of 9 Dec has a sha256 that starts with `736ca47e` and 976723 bytes.

Do not delete that folder. If the numbers match (`src/kaibot/evaluation/registry_floor.json`), Product decides on the
merge (`scripts/trial_registry.py compare`, then `union`): it changes what every later gate counts.

### The nightly job and iCloud Drive

macOS closes iCloud Drive to a program until it is allowed. A script has no permission of its own: the program that
runs it is asked about, and for the nightly job that is `/bin/bash`, not Terminal. So a copy by hand works and the
nightly one says "Operation not permitted". **Full Disk Access for `/bin/bash`** fixes it with what is there today. It
is wide: every bash script launchd starts for this user may then read the user's mail and files. "Files and Folders"
is narrower, but it has no + button: an entry appears only when macOS has asked, and a background job may be refused
unasked. A narrower right needs a small signed app of its own that writes the copy (Apple: "package your script as a
standalone program", [On File System Permissions](https://developer.apple.com/forums/thread/678819)); there is none
yet. An external disk needs a permission too. Without any, the copy can be made by hand from Terminal.

## Restore drill

`scripts/restore_drill.sh` rebuilds the engine and the runner state from a backup in a temporary folder, then checks
them. It starts no engine, watchdog or runner and writes nothing in the live `data/`. It talks to neither the broker
nor Supabase.

The newest local archive:

```bash
./scripts/restore_drill.sh
```

The newest off-box copy; it asks for the key. The folder is the one the backup uses: `KAIBOT_BACKUP_OFFBOX_DIR`, else
iCloud Drive's `kaibot-backups`:

```bash
./scripts/restore_drill.sh --offbox --ask-key
```

One file, and keep the result:

```bash
./scripts/restore_drill.sh --archive <file> --keep --into ~/kaibot-restore
```

**What is on the disk while it runs.** The key itself never is. What it opens is, decrypted, in the temporary folder:
the archive, the database dump, and the accounts and Vault secrets once they are loaded into the scratch Postgres (in
its data folder, which only this user can read). That Postgres is deleted once it is checked, also with `--keep`, and
the whole folder at the end, also after Ctrl-C or when the window is closed. After a power cut it stays: this lists what is left, to delete by hand.

```bash
ls -d "$TMPDIR"kaibot-restore-*
```

What it does and checks (exit 0 when every check passes, 1 when one fails):
1. It decrypts the copy (`.age` with the key from `--ask-key`, a hidden prompt, or from a key file, `--identity`; `.enc` with the passphrase file) and unpacks it. It refuses any
   member that would land outside the folder.
2. Every file against `MANIFEST.sha256`: none missing, none changed, none extra.
3. **The engine.** It makes a fresh clone of the checkout at the backup's pinned release (`data/RELEASE`, else
   HEAD) in `<tmp>/kaibot`, with the restored `data/` laid into it. The journal is opened with the engine's own
   `Journal`, which checks the structure and every entry's checksum, as a start does (a failure here would be exit
   code 4). It is then folded with `JournalStore`, which gives the tables and their row counts, the journal id and
   the last entry. The holder id must be there.
4. **The research stores.** `trials.jsonl` is read as the gate reads it: rows, configurations, unreadable lines.
   The fundamentals parquet row count is taken, and the files in listings, reports and alarm are counted.
5. **The runner.** Its stores are laid into `<tmp>/kaibot-runner/data/`. `done.json` must parse, and its job ids
   are counted. Its `trials.jsonl`, `reports/`, `alarm/` and `fundamentals/` are checked as in step 4. An archive
   without them (one from before #890) fails here.
6. **Each registry against the live one** (#890), read only: the restored `runner/data/trials.jsonl` against
   the runner's (`KAIBOT_RUNNER_CHECKOUT`, else where its daemon runs, #837, else `~/Projects/kaibot-runner`), and the engine's against
   `~/Projects/kaibot/data/trials.jsonl`. The registry is append-only, so the restored file must be the live file or
   its start (rows written since the backup are counted). Any other content fails: the archive holds another
   registry than the one in use. Rows and the first 16 hex of the sha256 are printed.
   **The records that nobody can fetch or make again** (R9-ENGINE-1): each hold-out log against the live one in the same
   way, and every other line of `RECORDS`: the files are there and can be read. A record that Mac did not have is noted.
   An archive of a release from before this change has no such list and FAILS on this one line, which names what it lacks. The rest of
   it can still be restored.
7. **The database** (#889). `supabase/kaibot.sql.gz` is loaded into a throwaway Postgres cluster in the temporary
   folder (unix socket only, never Supabase; the server binaries come from `brew install postgresql@17`). An
   encrypted dump (`.gz.age`) needs `--identity`. Without one it is noted and not loaded. The drill prints the row
   counts of `kaibot.run`, `kaibot.ledger` and `kaibot.trade`, the number of kaibot tables and the migration history
   rows. Load errors fail the drill, except harmless ones: a setting the scratch server lacks, an object that
   already exists, and, when no auth part was loaded, the owner and profile rows' links to `auth.users` (counted). An
   archive without a dump (not set up) is noted.
   **Since audit 6 O-4 (#1552)** the dump's other parts load too, in a real restore's order: `auth` (accounts and
   identities) before the kaibot dump, so the owner's rows keep their links; then `vault` and `cron`. Only the
   NAMES of the Vault secrets are checked and printed, never a value: the paper pair (`kaibot_alpaca_paper_key_id`,
   `kaibot_alpaca_paper_secret`) must be there. The cron part must hold `kaibot_deadman` and `kaibot_deadman_watch`,
   active. A part that is missing fails the drill if it should be there and does not load; a part that is absent
   from the archive, or age-encrypted without `--identity`, is noted.
   **Since R2-OPS-1** the `guards` part loads after the rights. Afterwards the four triggers on `auth` tables and the
   three policies on `realtime.messages` must be there; each missing one is named. An archive from before that part
   FAILS on this one line. It can still be restored: see step 2 of "A real database restore".
8. When it picks the newest backup itself (no `--archive`), that backup must be under 36 hours old.

It prints one block (`restore drill <date>: PASSED`, one line per check). `--record FILE` also writes it, dated, to
a new file, with `~` in place of the home folder (the record goes into a public repository). Run it once after
setting up the off-box copy, then once a month with the key from Passwords.

### The drill record

Records live in [`drill_records/`](drill_records/), one file per drill, `YYYY-MM-DD-restore.md`. On the Mac:

```bash
cd ~/Projects/kaibot
./scripts/restore_drill.sh --offbox --ask-key --record ~/Desktop/$(date +%F)-restore.md
```

Send the file to Product, who commits it to `docs/ops/drill_records/`. (Writing it into the engine's checkout would
leave an uncommitted file there, which `checkout_drift.sh` reports at every start.) A record is written for a FAILED
drill too: it is the finding. Audit 3's acceptance test is a dated PASSED record from the Mac in which the runner's
`trials.jsonl` line says "the same as" the runner's file (or names the rows appended since).
`tests/unit/test_backup_restore.py` runs the drill on every pull request with a synthetic Mac. That covers age (a
stand-in when the binary is missing), openssl, a damaged journal, a changed file and an archive that tries to write
outside its folder.

**A real restore** (the Mac's disk is lost) follows the same steps on the new machine:
1. Clone the repository and install (`docs/ops/always_on.md`).
2. Put the secrets back from their second copy.
3. Run the drill with `--keep --into ~/kaibot-restore`.
4. **Is the journal the newest?** If the old Mac still traded after the backup, Supabase is ahead of the restored
   `data/live/journal.sqlite`, and the engine refuses it (exit 4). That is right: do not force it. Then copy everything
   in step 5 except `data/live/journal.sqlite`, and follow [ledger.md](ledger.md#taking-over-standby-new-machine-restore),
   "Taking over": the engine starts without a journal file and takes its book from Supabase.
5. With no engine running anywhere, copy `~/kaibot-restore/kaibot/data/` into `~/Projects/kaibot/data/`. Install
   the runner (`scripts/install_runner.sh`), then copy `~/kaibot-restore/kaibot-runner/data/` (its `trials.jsonl`,
   `reports/`, `alarm/`, `fundamentals/`, `holdout_access.jsonl` and `runner/done.json`) over the runner checkout's own
   copies. First delete `data/holdout_access.jsonl` there if it is a link to the engine's (`ls -l` shows it), or the copy
   would overwrite the engine's log.
   - The archive has no `holdout_access.jsonl` (an older release made it)? Then the count of hold-out reads is lost.
     Before any run with `--open-holdout`, Product counts the reads that were posted to GitHub (one for each weekly
     tracking report) and decides on the opening.
   - `data/HOLD` or `data/AUTO_RELEASE_OFF` was there? Then the engine is still on hold, or takes no new release, until
     `./scripts/service.sh unhold` or `rm data/AUTO_RELEASE_OFF`.
6. Start the engine. The lease and the journal identity check against Supabase decide whether it may run
   ([run_engine.md](run_engine.md#engine-lease-one-engine-whatever-the-machine)). A journal older than the one
   Supabase has seen is refused by design (`IdentityError`): go back to step 4.

## The owner's restore drill (audit 6 O-4, #1552)

CI proves the scripts: every pull request backs up a scratch "production" (all migrations, an account, the paper
pair in a stand-in Vault, the dead-man's cron jobs) and restores it into a second scratch Postgres
(`tests/unit/test_restore_drill_o6_4.py`, `tests/unit/test_backup_db_dump.py`). Only the owner can prove the real
thing: that the saved key opens the real off-box copy, that the real dump has every part, and that the runner's
stores are in it. Once now, then monthly; `.github/workflows/restore-drill-age.yml` opens an issue on the 2nd of
the month when the newest `docs/ops/drill_records/*-restore.md` is more than 35 days old (`scripts/restore_drill_age.py`).

**Before (once, about 10 minutes).** An age key (`./scripts/backup_local.sh --setup`, step 1): without it the auth
and Vault parts are never written. `brew install postgresql@17` for the scratch server. The off-box copy set up and
one nightly backup since. The libpq service of the dump (`KAIBOT_BACKUP_PGSERVICE` or `KAIBOT_MIGRATIONS_PGSERVICE`)
connects as a role that may read `auth.users` and `vault.decrypted_secrets` (the `postgres` role does); otherwise
the backup prints `no auth part in the dump: it could not be read` and the drill notes it.

**The drill (about 5 minutes, any time; it never touches Supabase, the broker or the live `data/`).**
```bash
cd ~/Projects/kaibot
./scripts/backup_local.sh
./scripts/restore_drill.sh --offbox --ask-key --record ~/Desktop/$(date +%F)-restore.md
```
The backup must print, after the dump's own line, five lines `backup: database dump supabase/...`: `rights.sql.gz.age`,
`guards.sql.gz.age`, `cron.sql.gz.age`, `auth.sql.gz.age` and `vault.sql.gz.age`. A line `backup: WARNING no guards part`
does not fail the backup, but the drill will fail until it is gone.

**PASSED** needs these lines: `decrypted .age copy`; the manifest; the engine journal; both registries "the same as"
(or rows appended since); both `holdout_access.jsonl` lines the same way, or named in `records not on that Mac` (an
archive of an older release has no such list and FAILS: make a new backup first); `database: dump loaded ...`; `rights part loaded: service_role writes ...` (an archive from
before #2041 has no such part and FAILS: make a new backup first); `guards part loaded: sign-up by invite only ...` (the
same for an archive from before R2-OPS-1); `auth part loaded: N accounts` (N is the number of people
who sign in); `Vault part loaded: N secrets`; `cron part loaded: ... (kaibot_deadman, kaibot_deadman_watch active)`.
Send the file to Product for `docs/ops/drill_records/`. A FAILED record is sent too: it is the finding.

**A real database restore** (the project is lost). Outside 09:30-16:00 ET, the engine stopped
(`./scripts/service.sh hold`), on a new Supabase project:
1. Decrypt and unpack the newest off-box copy: `./scripts/restore_drill.sh --offbox --ask-key --keep --into ~/kaibot-restore`
   (it also checks it); the parts are in `~/kaibot-restore/unpacked/kaibot/supabase/`.
2. In this order, with psql through a libpq service of the NEW project (never a connection string):
   `read -rs K; printf '%s\n' "$K" | age -d -i - auth.sql.gz.age | gunzip | psql -v ON_ERROR_STOP=1` (paste the key at
   the empty line, Return; `unset K` at the end), then the kaibot dump
   (`gunzip -c kaibot.sql.gz | psql`, or its `.age` the same way), then **at once the rights**
   (`rights.sql.gz`, or its `.age`: `gunzip -c rights.sql.gz | psql -v ON_ERROR_STOP=1`), then **at once the guards**
   (`guards.sql.gz`, or its `.age`, the same way), then `vault.sql.gz.age`, then `cron.sql.gz`. These commands write nothing decrypted to a file. The rights are not optional (audit 8 O8-3, #2041):
   the dump holds no grant, so until they are loaded the engine cannot write, and a new Supabase project lets anyone with
   the public key call every function of `public`. Load them as the project's `postgres` role. A line `-- not restored`
   names a role of the old project that you set up again by hand (the backup's own reader, for example).
   The guards are not optional either: until they are loaded anyone can make an account, invites give no profile and the
   dashboard gets no live prices. **An older backup has no `guards` file.** Then load
   `psql -v ON_ERROR_STOP=1 -f ~/Projects/kaibot/scripts/restore_guards.sql` at this point instead (any newer copy of the
   repository has the file). Keep e-mail sign-up off in the new project (Authentication, Sign In / Providers) until the
   check in step 3 is good.
3. Check: `select kb_schema_level();` the level of the dump; `select count(*) from auth.users;`;
   `select has_function_privilege('anon', 'public.kb_notify_claim(integer)', 'execute');` **false**;
   `select has_table_privilege('service_role', 'kaibot.event', 'insert');` **true**;
   `select tgname from pg_trigger where tgname like 'kaibot%' and tgrelid::regclass::text like 'auth.%';` **4 rows**,
   `kaibot_invite_admit` and `kaibot_invite_redeem` among them;
   `select policyname from pg_policies where schemaname = 'realtime' and policyname like 'kb %';` **3 rows**;
   `select name from vault.secrets;` (names only); `select jobname, active from cron.job;` both dead-man jobs.
4. Point the engine's `.env`, the dashboard (Vercel) and the Edge Functions at the new project (its URL and keys:
   [secrets.md](secrets.md)), then start the engine. The lease and journal identity checks decide whether it may run.

## Secrets: a second copy off the Mac

Secrets are never in a backup, local or off-box. A disk lost with them on it is a compromise, and backups are copied
around. So they need a second copy of their own, kept **off the Mac**: in your password manager (a secure note per
file), or on an encrypted USB stick stored somewhere other than the Mac. Keep it current. Each time a key is rotated,
update the copy the same day.

| Secret | Where on the Mac | Also held by |
|---|---|---|
| `~/Projects/kaibot-secrets/.env` (Supabase service key, Alpaca paper keys, Anthropic key, Healthchecks ping URL, SEC user agent) | the engine | the Alpaca, Supabase, Anthropic and Healthchecks dashboards can issue new ones |
| `~/Projects/kaibot-secrets/helper.env` (the helpers' narrow key, the relay's Alpaca keys) | the ticker worker and price relay | [helper_role.md](helper_role.md) |
| `~/Projects/kaibot-secrets/staging.env`, if any | the staging account | its dashboards |
| `~/Projects/kaibot-runner/data/runner/healthchecks_url` | the runner | Healthchecks.io |
| `~/Projects/kaibot-secrets/data.env`, if any (the data-only Alpaca pair, Alpha Vantage) | the ticker checks, the price relay, the earnings job | their dashboards |
| `~/.pgpass`, `~/.pg_service.conf` | the database dump and the migration check | set up again: [migrations_pending.md](migrations_pending.md) |
| `~/kaibo-android-key/` (`kaibo.jks`, `password.txt`) | the Android app's signature | **nobody else**: without it a new version cannot replace the app on the phone; it has to be deleted there first |
| the age private key (`AGE-SECRET-KEY-1...`) | **in no file**: the Passwords app, "kaibot backup key" | nobody else: if it is lost, the off-box copies and the database parts are lost |
| `~/Projects/kaibot-secrets/backup.pass` (openssl only) | the backup | nobody else |
| the dead-man's paper keys | Supabase Vault ([failsafe.md](failsafe.md)) | the `.env` (the same keys) |

Without its second copy, a lost Mac means issuing every key again. That is possible, but the dead-man's Vault
copy, the helpers and the Healthchecks checks then all have to be set up again in one sitting.
