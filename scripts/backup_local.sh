#!/usr/bin/env bash
# Nightly backup of what exists only on this Mac (issue #121; audit 2 ticket 7.5, #715). Run by the daily launchd
# job; safe by hand.
#   ./scripts/backup_local.sh          one archive now, its encrypted off-box copy if one is set up, then prune
#   KAIBOT_ENGINE_CHECKOUT=~/Projects/kaibot ./scripts/backup_local.sh   the same, run from another copy of the repository
#   ./scripts/backup_local.sh --setup  print the one-time commands for the encrypted off-box copy (changes nothing)
# What (docs/ops/backup_restore.md):
# - the engine: data/live (holder id, trial log, running release; any *.sqlite journal copied consistently with
#   sqlite3), data/RELEASE and data/release_history.log;
# - the research stores in data/: fundamentals/ (without raw/, the download cache that --build re-reads and a fetch
#   downloads again), listings/, reports/, alarm/ and trials.jsonl (what the engine and hand runs read and write);
# - the research runner's stores (audit 3 O-20, #890): since #733 the runner's jobs write fundamentals/, reports/,
#   alarm/ and trials.jsonl in the runner's checkout only, so those come from <runner checkout>/data/ into
#   runner/data/ (both trial registries are kept while two exist, O-8); and its state, data/runner/done.json (lost,
#   every queued job runs again);
# - the registry the runner left behind when it moved to a user of its own (#837): install_runner.sh --daemon copied
#   its state and outputs, not trials.jsonl, so ~/Projects/kaibot-runner/data/trials.jsonl in this user's home may hold
#   trial rows that are nowhere else (restore drill of 23 Dec 2026: 893 rows, the live registry has 537). A plain file
#   there that is not the live registry goes into runner-old/data/trials.jsonl; also from ~/Library/Kaibo/runner, where
#   the move to one folder (#2114) takes that copy. Once it was kept ($KAIBOT_BACKUP_DIR/.runner-old-kept), an archive
#   without it is a WARNING (exit 3) every night;
# - the records that nobody can fetch or make again (R9-ENGINE-1; the list is ONLY_HERE below): the hold-out access log of
#   the engine's, the runner's and the runner's old checkout (lost, a used-up opening is allowed again), the new-listing
#   watch and the earnings calendar's snapshots (their dates are the night of the collection), what was spent of the
#   Databento credit, the vendor's changed prices, the hold and the refused releases. RECORDS in the archive says how
#   many files of each there were, 0 when this Mac has none; the drill reads it;
# - the logs (logs/ and ~/Library/Logs/kaibot);
# - the database (audit 3 O-15, #889; Supabase's free plan keeps no backup): a logical dump of the schemas kaibot and
#   public and of the migration history (supabase_migrations.schema_migrations), data and schema, no owners, no
#   grants, as supabase/kaibot.sql.gz; the grants and default rights of both schemas (supabase/rights.sql.gz, audit 8
#   O8-3, #2041); Kaibo's triggers and policies on auth and realtime tables (supabase/guards.sql.gz, R2-OPS-1); and
#   (audit 6 O-4, #1552) the kaibot pg_cron jobs (supabase/cron.sql.gz),
#   and, only age-encrypted, auth's users and identities and the Vault secrets (supabase/auth.sql.gz.age,
#   supabase/vault.sql.gz.age; never in plain, not even for a moment on disk). With an age recipients file the dump is encrypted
#   in the archive too (supabase/kaibot.sql.gz.age), so the local archive holds no plain database rows. pg_dump runs
#   through the libpq service $KAIBOT_BACKUP_PGSERVICE (default: $KAIBOT_MIGRATIONS_PGSERVICE, the read-only check's
#   service of #888; the password in ~/.pgpass, never on a command line), in a read-only transaction;
# - MANIFEST.sha256, one line per file, which scripts/restore_drill.sh checks.
# Not the price-history cache (data/live/history, data/daily: downloaded again) and never a secrets file.
# Where: only off this Mac (the owner, 24 Dec 2026: their disk had filled up). The local archive in $KAIBOT_BACKUP_DIR
# (default ~/Projects/kaibot-backups) is deleted, with every older one, as soon as its off-box copy is written and read
# back; it stays only when there is no such copy (kept 5 days). $KAIBOT_BACKUP_KEEP_DAYS set: kept that many days anyway.
# Not started with less than $KAIBOT_BACKUP_MIN_FREE_GB (5) GB free: staging, archive and copy need about 4.
# Off-box (by default since #890, encrypted, never in plain): $KAIBOT_BACKUP_OFFBOX_DIR (iCloud Drive, an external
# disk); when it is not set, iCloud Drive's kaibot-backups folder if iCloud Drive is there. With an age recipients
# file ($KAIBOT_BACKUP_AGE_RECIPIENTS, default ~/Projects/kaibot-secrets/backup_age_recipients.txt; a public key
# only) or, without one, an openssl passphrase file ($KAIBOT_BACKUP_PASSFILE, default
# ~/Projects/kaibot-secrets/backup.pass); kept $KAIBOT_BACKUP_OFFBOX_KEEP_DAYS days (default 10). The off-box
# settings come from the environment, else the .env ($KAIBOT_ENV_FILE), as the service reads its settings. Neither
# key may sit inside a checkout.
# Exit codes (the daily job, service_run.sh, reads them):
#   0  the archive and its off-box copy were written;
#   3  the off-box copy or the database dump is NOT SET UP (no KAIBOT_BACKUP_OFFBOX_DIR, and no iCloud Drive or no
#      key for it; no libpq service for the dump): the local archive is written, a WARNING line says so and the
#      daily job pings Healthchecks /log, not /fail (#890 follow-up: an owner who has not set something up yet gets
#      a nightly note, not a nightly alarm). KAIBOT_BACKUP_DB=0 turns the dump off on purpose (no warning). Once a
#      dump has worked, a missing service is a failure (1). Also
#      (#837) when a file of the runner's checkout cannot be read by this user: it is left out, the WARNING names
#      it and the fix (sudo ./scripts/install_runner.sh --fix-perms --user <runner user>), up to the third day in a
#      row, which is exit 1 (audit 4 O-12, #1271); a record of ONLY_HERE that cannot be read: the same;
#      Audit 6 O-3 (#1551): "not set up" holds only until the first off-box copy is written. That copy leaves a
#      mark ($KAIBOT_BACKUP_DIR/.offbox-ok: the day and the folder); with the mark, "not set up" (iCloud Drive
#      signed out, the key file gone) is exit 1, a failure, not a nightly note;
#   1  a real failure: the off-box copy is set up (KAIBOT_BACKUP_OFFBOX_DIR named, or iCloud Drive and a key) and
#      could not be written (no key, a key inside a checkout, the disk not mounted, no access), the disk is nearly full, the dump is set up and
#      failed (no pg_dump, cannot connect, a pg_dump older than the server), or the archive itself failed. The local
#      archive is kept when its off-box copy is not there. Also (O-3, #1551): the copy read back is not the size written; or the off-box
#      folder is iCloud Drive and `brctl quota` says less than twice the copy's size is left (a full iCloud keeps
#      every copy on this Mac's disk only, and the copy would still look written).
#      Also: started in a copy of the repository that is not the engine's (no journal here, one in the engine's place):
#      refused, nothing is written. Its archive would be the newest one and hold no journal.
# The newest 3 off-box copies are never pruned, whatever their age (O-3: copies that stopped syncing).
set -euo pipefail
umask 077  # the archives hold the database and the journal: only this user may read them
SELF="$(cd "$(dirname "$0")" && pwd -P)"  # this script's own folder: its helper files come from here
cd "${KAIBOT_ENGINE_CHECKOUT:-$(dirname "$0")/..}"  # named: another copy of the scripts backs up the engine's checkout
REPO="$(pwd -P)"
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
RUNNER="${KAIBOT_RUNNER_CHECKOUT:-$HOME/Library/Kaibo/runner}"  # after the move (docs/ops/one_kaibo_folder.md)
[ -n "${KAIBOT_RUNNER_CHECKOUT:-}" ] || [ -d "$RUNNER" ] || RUNNER="$HOME/Projects/kaibot-runner"
# #837: once the runner is a daemon of its own user (install_runner.sh --daemon), its checkout is the daemon's
RUNNER_DAEMON="${KAIBOT_RUNNER_DAEMON_PLIST:-/Library/LaunchDaemons/com.kaibot.research-runner.plist}"
if [ -z "${KAIBOT_RUNNER_CHECKOUT:-}" ] && [ -f "$RUNNER_DAEMON" ] && command -v plutil >/dev/null 2>&1; then
  RUNNER="$(plutil -extract WorkingDirectory raw -o - "$RUNNER_DAEMON" 2>/dev/null || echo "$RUNNER")"
fi

# A setting: the environment when set there, else the .env, else the default (service_run.sh's `setting`); a
# leading ~/ is the home folder.
setting() {  # setting NAME DEFAULT
  local name="$1" def="$2" line v
  if [ -n "${!name+x}" ]; then
    v="${!name}"
  else
    line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?$name=" "$ENV_FILE" 2>/dev/null | tail -n 1 || true)"
    v="${line#*=}"
    v="${v%% \#*}"
    v="$(printf '%s' "$v" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    v="${v#\"}"; v="${v%\"}"; v="${v#\'}"; v="${v%\'}"
  fi
  [ -n "$v" ] || v="$def"
  case "$v" in "~/"*) v="$HOME/${v#\~/}" ;; esac
  printf '%s\n' "$v"
}
DEST="$(setting KAIBOT_BACKUP_DIR "$HOME/Projects/kaibot-backups")"
KEEP="$(setting KAIBOT_BACKUP_KEEP_DAYS "")"  # unset: none once the off-box copy is written, else 5 days
MIN_FREE_GB="$(setting KAIBOT_BACKUP_MIN_FREE_GB 5)"
OFFBOX="$(setting KAIBOT_BACKUP_OFFBOX_DIR "")"
ICLOUD="$HOME/Library/Mobile Documents/com~apple~CloudDocs"
OFFBOX_KEEP="$(setting KAIBOT_BACKUP_OFFBOX_KEEP_DAYS 10)"
AGE_RCPT="$(setting KAIBOT_BACKUP_AGE_RECIPIENTS "$HOME/Projects/kaibot-secrets/backup_age_recipients.txt")"
PASSFILE="$(setting KAIBOT_BACKUP_PASSFILE "$HOME/Projects/kaibot-secrets/backup.pass")"
# #890: the off-box copy is the default; iCloud Drive when nothing else is named. It counts as set up when the
# folder is named (KAIBOT_BACKUP_OFFBOX_DIR) or iCloud Drive is there and a key exists; otherwise NOT_SET_UP says
# why, and the backup ends with a warning (exit 3), not a failure.
OFFBOX_DEFAULT="" NOT_SET_UP=""
if [ -z "$OFFBOX" ]; then
  if [ ! -d "$ICLOUD" ]; then
    NOT_SET_UP="no KAIBOT_BACKUP_OFFBOX_DIR and no iCloud Drive"
  elif [ ! -f "$AGE_RCPT" ] && [ ! -f "$PASSFILE" ]; then
    NOT_SET_UP="no KAIBOT_BACKUP_OFFBOX_DIR, and no key for iCloud Drive's kaibot-backups"
  else
    OFFBOX="$ICLOUD/kaibot-backups"; OFFBOX_DEFAULT=1
  fi
fi
SVC_LOGS="${KAIBOT_LOG_DIR:-$HOME/Library/Logs/kaibot}"
DB_ON="$(setting KAIBOT_BACKUP_DB 1)"
PGSVC="$(setting KAIBOT_BACKUP_PGSERVICE "$(setting KAIBOT_MIGRATIONS_PGSERVICE "")")"

if [ "${1:-}" = "--setup" ]; then
  cat <<EOF
One-time setup of the encrypted off-box copy (docs/ops/backup_restore.md). Nothing here was run.

1. A key pair with age (recommended: only the PUBLIC key stays on this Mac):
     brew install age
     ./scripts/backup_new_key.sh
   It puts the private key on the clipboard for the Passwords app, asks for it back to prove it is saved, and only
   then writes the public key to ~/Projects/kaibot-secrets/backup_age_recipients.txt. No file holds the private key.
   Without age: an openssl passphrase (then the key does stay on the Mac; keep a second copy off it too):
     openssl rand -base64 48 > ~/Projects/kaibot-secrets/backup.pass && chmod 600 ~/Projects/kaibot-secrets/backup.pass
2. Choose the folder and add it to $ENV_FILE (one line; quotes because of the spaces). Without the line, iCloud
   Drive's kaibot-backups folder is used when iCloud Drive is on and a key exists; until one of the two, every
   nightly backup ends with a WARNING (a Healthchecks log entry, no alarm) and nothing leaves the Mac. Once the
   folder is named, a copy that cannot be written FAILS the nightly backup:
     iCloud Drive:  KAIBOT_BACKUP_OFFBOX_DIR="~/Library/Mobile Documents/com~apple~CloudDocs/kaibot-backups"
     external disk: KAIBOT_BACKUP_OFFBOX_DIR="/Volumes/<disk name>/kaibot-backups"
   Optional: KAIBOT_BACKUP_OFFBOX_KEEP_DAYS=10 (10 copies of 400 MB are 4 GB of iCloud Drive).
3. Once by hand in Terminal (macOS may ask to allow access to iCloud Drive or the disk; allow it):
     ./scripts/backup_local.sh
4. The restore drill (the encrypted copy, into a temporary folder); it asks for the key, unseen:
     ./scripts/restore_drill.sh --offbox --ask-key
5. A second copy of the secrets off the Mac (they are never in a backup): docs/ops/backup_restore.md, "Secrets".
6. The database dump (Supabase's free plan keeps no backup): pg_dump (brew install libpq) and a libpq service with
   its password in ~/.pgpass. The migration record check's service (KAIBOT_MIGRATIONS_PGSERVICE, #888) is used when
   set; or name one: KAIBOT_BACKUP_PGSERVICE=kaibot-prod in $ENV_FILE (docs/ops/migrations_pending.md, "The weekly
   comparison", has the two files). The restore drill loads it into a scratch Postgres (brew install postgresql@17).

Now: off-box folder ${OFFBOX:-(not set up: ${NOT_SET_UP}; the nightly backup WARNS until it is)}${OFFBOX_DEFAULT:+ (iCloud Drive, the default)}; age recipients ${AGE_RCPT} ($( [ -f "$AGE_RCPT" ] && echo present || echo missing));
passphrase file ${PASSFILE} ($( [ -f "$PASSFILE" ] && echo present || echo missing)); age $(command -v age >/dev/null 2>&1 && echo installed || echo "not installed");
database dump $( [ -n "$PGSVC" ] && echo "through libpq service $PGSVC" || echo "not set up"); pg_dump $(command -v pg_dump >/dev/null 2>&1 && echo installed || echo "not installed").
EOF
  exit 0
fi

# O8-4 (#2042): each reason for exit 1 as one word, for the nightly job's result on the dashboard
why() { [ -z "${KAIBOT_BACKUP_WHY_FILE:-}" ] || echo "$1" >> "$KAIBOT_BACKUP_WHY_FILE" 2>/dev/null || true; }

inside() {  # inside PATH DIR: PATH is DIR or below it (both made absolute; a missing PATH uses its folder)
  local p="$1" d="$2" pd
  [ -d "$d" ] || return 1
  d="$(cd "$d" && pwd -P)"
  pd="$(cd "$(dirname "$p")" 2>/dev/null && pwd -P)" || return 1
  case "$pd/" in "$d"/*) return 0 ;; esac
  return 1
}

# From another copy of the repository the engine's checkout has to be named: that archive would have no journal, and be
# the newest, which the drill and a restore take first
if [ ! -f data/live/journal.sqlite ]; then
  for e in Projects/kaibot Library/Kaibo/engine; do
    [ -f "$HOME/$e/data/live/journal.sqlite" ] || continue
    echo "backup REFUSED: $REPO is not the engine's folder (it has no data/live/journal.sqlite). Nothing was written." \
         "Use this command:" >&2
    echo "KAIBOT_ENGINE_CHECKOUT=~/$e ./scripts/backup_local.sh" >&2
    exit 1
  done
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
mkdir -p "$DEST"
find -H "$DEST" -maxdepth 1 -name 'kaibot-*.tar.gz.part' -type f -mmin +720 -delete  # cut short on an earlier night
case "$MIN_FREE_GB" in ""|*[!0-9]*) MIN_FREE_GB=5 ;; esac
FREE_KB="$(df -Pk "$DEST" | awk 'END {print $4}')"
if [ "${FREE_KB:-0}" -lt $((10#$MIN_FREE_GB * 1048576)) ]; then  # 24 Dec 2026: a full disk cut the off-box copy short
  echo "backup FAILED: $((${FREE_KB:-0} / 1048576)) GB free on this disk, $MIN_FREE_GB are needed; nothing was written or deleted." \
       "Local archives take $(du -sh "$DEST/" 2>/dev/null | cut -f1) in $DEST" >&2
  why archive
  exit 1
fi
STAGE="$(mktemp -d)"; COPYING=""; trap 'rm -rf "$STAGE"; [ -z "$COPYING" ] || rm -f "$COPYING"' EXIT
B="$STAGE/kaibot"
mkdir -p "$B/data"

# the engine
if [ -d data/live ]; then
  mkdir -p "$B/data/live"
  (cd data/live && find . -path ./history -prune -o -type f ! -name '*.sqlite' ! -name '*.sqlite-*' -print) |
    while read -r f; do mkdir -p "$B/data/live/$(dirname "$f")"; cp -p "data/live/$f" "$B/data/live/$f"; done
  find data/live -path data/live/history -prune -o -type f -name '*.sqlite' -print | while read -r db; do
    out="$B/$db"; mkdir -p "$(dirname "$out")"
    if command -v sqlite3 >/dev/null 2>&1; then sqlite3 "$db" ".backup '$out'"; else cp -p "$db" "$out"; fi
  done
fi
for f in data/RELEASE data/release_history.log; do [ -f "$f" ] && cp -p "$f" "$B/$f"; done

# the research stores (audit 2 7.5)
for d in fundamentals listings reports alarm; do
  [ -d "data/$d" ] || continue
  (cd data && find "$d" -path "fundamentals/raw" -prune -o -type f -print) | while read -r f; do
    mkdir -p "$B/data/$(dirname "$f")"; cp -p "data/$f" "$B/data/$f"
  done
done
[ -f data/trials.jsonl ] && cp -p data/trials.jsonl "$B/data/trials.jsonl"

# the research runner's stores (audit 3 O-20, #890): what its jobs write, in its own checkout since #733
# (docs/ops/research_runner.md, "data/"). -H: a store that is a link is followed once; nothing below it is.
# #837: the runner is a macOS user of its own; install_runner.sh --daemon (or --fix-perms) makes these stores
# readable by the group kaibot-trials, which this user is in. What this user still cannot read is left out with a
# WARNING naming the fix (exit 3 at the end, a Healthchecks /log), never a failure: the rest of the archive is kept.
RUNNER_SKIP="$STAGE/runner-unreadable"; : > "$RUNNER_SKIP"
denied() {  # denied ERR: the folders that find could not list ("Permission denied"), from its messages in the file ERR
  { grep 'Permission denied' "$1" || true; } | sed -e 's/^find: //' -e 's/: Permission denied$//' |
    sed -e "s/[\`'\"]//g" -e "s/$(printf '\342\200\230')//g" -e "s/$(printf '\342\200\231')//g" -e 's|$|/|'
}
runner_cp() {  # runner_cp REL: $RUNNER/data/REL into runner/data/REL of the archive, or noted as unreadable
  local rel="$1"
  if [ -r "$RUNNER/data/$rel" ] && mkdir -p "$B/runner/data/$(dirname "$rel")" &&
     cp -p "$RUNNER/data/$rel" "$B/runner/data/$rel" 2>/dev/null; then
    return 0
  fi
  rm -f "$B/runner/data/$rel"; echo "data/$rel" >> "$RUNNER_SKIP"
}
if [ -d "$RUNNER/data" ]; then
  for d in fundamentals reports alarm; do
    [ -e "$RUNNER/data/$d" ] || continue
    if [ ! -r "$RUNNER/data/$d" ] || [ ! -x "$RUNNER/data/$d" ]; then echo "data/$d/" >> "$RUNNER_SKIP"; continue; fi
    (cd "$RUNNER/data" && find -H "$d" -path "fundamentals/raw" -prune -o -type f -print 2>"$STAGE/find.err" || true) |
      while read -r f; do runner_cp "$f"; done
    # a folder below the store that cannot be listed: find says "Permission denied"
    denied "$STAGE/find.err" | sed 's|^|data/|' >> "$RUNNER_SKIP"
  done
  [ ! -e "$RUNNER/data/trials.jsonl" ] || runner_cp trials.jsonl
else
  echo "backup: WARNING no runner checkout at $RUNNER (KAIBOT_RUNNER_CHECKOUT): its research stores are not in this archive"
fi

# the registry left behind in this user's home by the runner's move (#837; above): kept until someone merges it. Its
# folder is ~/Projects/kaibot-runner, and ~/Library/Kaibo/runner after the move to one folder (#2114)
OLD_KEPT="" OLD_MARK="$DEST/.runner-old-kept" OLD_RC=0  # the mark: the day, the rows and the file of the last one kept
for o in "$HOME/Projects/kaibot-runner" "$HOME/Library/Kaibo/runner"; do
  f="$o/data/trials.jsonl"
  if [ -f "$f" ] && [ ! -L "$f" ] && ! [ "$o" -ef "$RUNNER" ] && ! cmp -s "$f" data/trials.jsonl; then
    to="runner-old/data/trials.jsonl"
    [ -z "$OLD_KEPT" ] || to="runner-old/data/trials-2.jsonl"  # both places: neither is dropped
    mkdir -p "$B/runner-old/data"; cp -p "$f" "$B/$to"
    OLD_KEPT="$(date +%F) $(wc -l < "$f" | tr -d ' ') $f"
    echo "backup: note: the runner's old registry $f ($(wc -l < "$f" | tr -d ' ') rows) is not the live one: kept as $to"
  fi
done
if [ -z "$OLD_KEPT" ] && [ -s "$OLD_MARK" ]; then
  OLD_RC=3
  echo "backup: WARNING the runner's old registry is GONE and not in this archive: $(cut -d ' ' -f 3- "$OLD_MARK")" \
       "($(cut -d ' ' -f 2 "$OLD_MARK") rows). The archives until $(cut -d ' ' -f 1 "$OLD_MARK") have it as runner-old/;" \
       "off-box copies are deleted after $OFFBOX_KEEP days, so put it back from one now. If it was merged on purpose, delete $OLD_MARK"
fi

# R9-ENGINE-1: the records that nobody can fetch or make again. A new one of that kind goes into ONLY_HERE
# (docs/ops/backup_restore.md, "What is in no backup"). From data/alt only the sources that may be used, each by its name
# (a test compares them with the collectors), without a lock, a half-written file and the SEC ticker list (downloaded
# again). What this user cannot read is left out with a WARNING, as for the runner's files: the archive is written
ONLY_HERE="data/holdout_access.jsonl data/alt data/earnings/calendar data/databento/ledger.jsonl data/daily/revisions.csv
data/universe/holdings_state.json data/HOLD data/AUTO_RELEASE_OFF data/auto_release/refused"
ALT_HERE="data/alt/_meta data/alt/listings data/alt/form4 data/alt/form4_filings data/alt/gdelt_doc"
REC_SKIP="$STAGE/records-unreadable"; : > "$REC_SKIP"
record_cp() {  # record_cp FILE TO: into the archive as TO, or noted as unreadable
  if [ -r "$1" ] && mkdir -p "$B/$(dirname "$2")" && cp -p "$1" "$B/$2" 2>/dev/null; then return 0; fi
  rm -f "$B/$2"; [ ! -e "$1" ] || echo "$1" >> "$REC_SKIP"
}
for k in $ONLY_HERE $ALT_HERE; do
  p="$(dirname "$k")"
  if [ -d "$p" ] && [ ! -x "$p" ]; then echo "$p/" >> "$REC_SKIP"; continue; fi
  if [ "$k" = data/alt ] || [ ! -e "$k" ]; then continue; fi
  { find -H "$k" -type f ! -name .lock ! -name '*.tmp' ! -name sec_company_tickers.json -print 2>"$STAGE/find.err" || true; } |
    while IFS= read -r f; do record_cp "$f" "$f"; done
  denied "$STAGE/find.err" >> "$REC_SKIP"
done
[ ! -e "$RUNNER/data/holdout_access.jsonl" ] || runner_cp holdout_access.jsonl
# the runner's move to a user of its own (#837) left this log behind too
for o in "$HOME/Projects/kaibot-runner" "$HOME/Library/Kaibo/runner"; do
  f="$o/data/holdout_access.jsonl"; to="runner-old/data/holdout_access.jsonl"
  if [ ! -f "$f" ] || [ -L "$f" ] || [ "$o" -ef "$RUNNER" ]; then continue; fi
  [ ! -e "$B/$to" ] || to="runner-old/data/holdout_access-2.jsonl"
  record_cp "$f" "$to"
done
sort -u -o "$REC_SKIP" "$REC_SKIP"
for k in $ONLY_HERE runner/data/holdout_access.jsonl; do
  if awk -v k="$k" '$0 == k || index($0, k "/") == 1 || (/\/$/ && index(k "/", $0) == 1) { hit = 1 } END { exit !hit }' "$REC_SKIP" ||
     { [ "$k" = runner/data/holdout_access.jsonl ] && grep -qx data/holdout_access.jsonl "$RUNNER_SKIP"; }; then n=unreadable
  elif [ -e "$B/$k" ]; then n="$(find "$B/$k" -type f | wc -l | tr -d ' ')"
  else n=0; fi
  echo "$n $k"
done > "$B/RECORDS"
REC_RC=0 REC_DAYS_FILE="$DEST/.records-unreadable-days"  # the days in a row, as RUNNER_DAYS_FILE below
if [ -s "$REC_SKIP" ]; then
  REC_RC=3; today="$(date +%F)" unsaved=0
  [ "$(tail -n 1 "$REC_DAYS_FILE" 2>/dev/null)" = "$today" ] || echo "$today" >> "$REC_DAYS_FILE" ||
    { unsaved=1; echo "backup: note: cannot write $REC_DAYS_FILE"; }
  rec_days="$(grep -c . "$REC_DAYS_FILE" 2>/dev/null || true)"; rec_days=$((${rec_days:-0} + unsaved))
  echo "backup: WARNING $(wc -l < "$REC_SKIP" | tr -d ' ') record(s) in $REPO cannot be read by $(id -un) and are NOT in" \
       "this archive: $(head -n 5 "$REC_SKIP" | tr '\n' ' ')$([ "$(wc -l < "$REC_SKIP")" -le 5 ] || echo '... ')- nobody" \
       "can make them again. Fix, once for each of them: sudo chown -R $(id -un) <it> && chmod -R u+rX <it>" \
       "(in $REPO); the rest of the archive is kept"
  if [ "$rec_days" -ge 3 ]; then
    REC_RC=1; why records
    echo "backup FAILED: records have been unreadable on $rec_days days in a row (since $(head -n 1 "$REC_DAYS_FILE"));" \
         "they are missing from every archive since; make the fix above" >&2
  fi
else
  rm -f "$REC_DAYS_FILE" || echo "backup: note: cannot delete $REC_DAYS_FILE"
fi

# the research runner's state
if [ -d "$RUNNER/data/runner" ] && [ ! -x "$RUNNER/data/runner" ]; then echo "data/runner/" >> "$RUNNER_SKIP"
elif [ -e "$RUNNER/data/runner/done.json" ]; then runner_cp runner/done.json; fi
RUNNER_RC=0
# audit 4 O-12 (#1271): a warning every night for ever is no warning. The days with unreadable runner paths are kept
# in $DEST/.runner-unreadable-days (one date a line; a clean run removes it); on the third day in a row the backup
# fails (exit 1, a Healthchecks /fail) until the fix is made. The archive and its off-box copy are still written.
RUNNER_DAYS_FILE="$DEST/.runner-unreadable-days"
RUNNER_DAYS_MAX=3
if [ -s "$RUNNER_SKIP" ]; then
  RUNNER_RC=3
  mkdir -p "$DEST"
  today="$(date +%F)" unsaved=0
  [ "$(tail -n 1 "$RUNNER_DAYS_FILE" 2>/dev/null)" = "$today" ] || echo "$today" >> "$RUNNER_DAYS_FILE" ||
    { unsaved=1; echo "backup: note: cannot write $RUNNER_DAYS_FILE"; }
  runner_days="$(grep -c . "$RUNNER_DAYS_FILE" 2>/dev/null || true)"
  runner_days=$((${runner_days:-0} + unsaved))  # today counts also when it could not be written down
  echo "backup: WARNING $(wc -l < "$RUNNER_SKIP" | tr -d ' ') path(s) of the runner's checkout $RUNNER cannot be" \
       "read by $(id -un) and are NOT in this archive: $(head -n 5 "$RUNNER_SKIP" | tr '\n' ' ')" \
       "$([ "$(wc -l < "$RUNNER_SKIP")" -le 5 ] || echo '... ')- fix (once, as the owner, outside market hours):" \
       "sudo ./scripts/install_runner.sh --fix-perms --user $(ls -ld "$RUNNER" | awk '{print $3}')" \
       "(or sudo ./scripts/install_runner.sh --daemon --user <runner user> again); the rest of the archive is kept"
  if [ "$runner_days" -ge "$RUNNER_DAYS_MAX" ]; then
    RUNNER_RC=1; why runner
    echo "backup FAILED: the runner's checkout has had unreadable paths on $runner_days days in a row (since" \
         "$(head -n 1 "$RUNNER_DAYS_FILE")): its research stores are missing from every archive since; make the fix above" >&2
  fi
elif [ -d "$RUNNER" ]; then
  rm -f "$RUNNER_DAYS_FILE" || echo "backup: note: cannot delete $RUNNER_DAYS_FILE"
fi

[ -d logs ] && cp -pR logs "$B/logs"

# the database (audit 3 O-15, #889): one logical dump, read-only, through a libpq service (password in ~/.pgpass)
DB_WARN="" DB_FAIL=""
dump_err() {  # the first error line of the dump's own words, else its last line; never nothing
  local t
  t="$(grep -m1 -i error "$STAGE/pg_dump.err" 2>/dev/null || tail -n 1 "$STAGE/pg_dump.err" 2>/dev/null || true)"
  printf '%s' "${t:-no error text}" | cut -c"1-$1"
}
dump_db() {
  local out="$B/supabase/kaibot.sql.gz" opts=(--no-owner --no-privileges --quote-all-identifiers)
  mkdir -p "$B/supabase"
  command -v pg_dump >/dev/null 2>&1 || { DB_FAIL="pg_dump not found (brew install libpq; then add its bin/ to PATH)"; return; }
  if ! { PGSERVICE="$PGSVC" PGCONNECT_TIMEOUT=20 PGOPTIONS='-c default_transaction_read_only=on' \
           pg_dump "${opts[@]}" --schema=kaibot --schema=public </dev/null &&
         PGSERVICE="$PGSVC" PGCONNECT_TIMEOUT=20 PGOPTIONS='-c default_transaction_read_only=on' \
           pg_dump "${opts[@]}" --table=supabase_migrations.schema_migrations </dev/null
       } 2>"$STAGE/pg_dump.err" | gzip -9 > "$out"; then
    rm -f "$out"; DB_FAIL="pg_dump failed: $(dump_err 200)"; return
  fi
  if [ -f "$AGE_RCPT" ]; then  # encrypted in the archive too: no plain rows on this Mac
    command -v age >/dev/null 2>&1 || { rm -f "$out"; DB_FAIL="$AGE_RCPT is set up but age is not installed"; return; }
    age -R "$AGE_RCPT" -o "$out.age" "$out" || { rm -f "$out" "$out.age"; DB_FAIL="age could not encrypt the dump"; return; }
    rm -f "$out"; out="$out.age"
  fi
  echo "backup: database dump supabase/$(basename "$out") ($(du -h "$out" | cut -f1); libpq service $PGSVC)"
  dump_extra
}
# Audit 6 O-4 (#1552): what a restore needs beyond kaibot and public, each as SQL that loads into a new project:
#   supabase/rights.sql.gz[.age] who may do what (audit 8 O8-3, #2041; scripts/backup_rights.sql): the dump holds no
#                                grant, and without them the engine cannot write and anon may call every function;
#   supabase/guards.sql.gz[.age] Kaibo's triggers on auth tables and policies on realtime.messages (R2-OPS-1;
#                                scripts/backup_guards.sql): without them anyone can sign up to a restored database;
#   supabase/cron.sql.gz[.age]   the kaibot* pg_cron jobs (cron.schedule lines; the dead-man runs on them);
#   supabase/auth.sql.gz.age     auth.users and auth.identities rows (e-mails, password hashes): ONLY age-encrypted;
#   supabase/vault.sql.gz.age    every Vault secret as vault.create_secret(...): ONLY age-encrypted.
# Secrets never touch this disk in plain: psql writes into gzip into age, in one pipe. Without an age recipients file
# the auth and Vault parts are left out with a note (the openssl copy would hold them in plain on this Mac).
# A part that cannot be read (the service's role may not read auth or Vault) is a note, never a failure of the dump.
extra_q() {  # extra_q QUERY: one row a line, no header, read-only, through the service
  PGSERVICE="$PGSVC" PGCONNECT_TIMEOUT=20 PGOPTIONS='-c default_transaction_read_only=on' \
    psql -X -q -At -v ON_ERROR_STOP=1 -c "$1" </dev/null 2>>"$STAGE/pg_dump.err"
}
extra_part() {  # extra_part NAME SECRET QUERY...: supabase/NAME.sql.gz (.age when SECRET or an age key)
  local name="$1" secret="$2" out; shift 2
  out="$B/supabase/$name.sql.gz"
  if [ "$secret" = 1 ] && { [ ! -f "$AGE_RCPT" ] || ! command -v age >/dev/null 2>&1; }; then
    echo "backup: note: no $name part in the dump: it is written only age-encrypted (no age recipients file or no age)"
    return 0
  fi
  if [ -f "$AGE_RCPT" ] && command -v age >/dev/null 2>&1; then
    if ! { for q in "$@"; do extra_q "$q" || exit 1; done; } | gzip -9 | age -R "$AGE_RCPT" -o "$out.age"; then
      rm -f "$out.age"; echo "backup: note: no $name part in the dump: it could not be read ($(dump_err 160))"; return 0
    fi
    out="$out.age"
  elif ! { for q in "$@"; do extra_q "$q" || exit 1; done; } | gzip -9 > "$out"; then
    rm -f "$out"; echo "backup: note: no $name part in the dump: it could not be read ($(dump_err 160))"; return 0
  fi
  echo "backup: database dump supabase/$(basename "$out")"
}
dump_extra() {
  command -v psql >/dev/null 2>&1 || { echo "backup: note: no psql: the cron, auth and Vault parts are not in the dump"
    DB_FAIL="no psql, so no rights part: a database restored from this dump has no grants (brew install libpq)"; return 0; }
  # O8-3: any role can read the catalogs, so a rights part that is not there is a fault, not a missing permission
  local rights; rights="$(cat "$SELF/backup_rights.sql" 2>/dev/null || true)"
  [ -z "$rights" ] || extra_part rights 0 "$rights"
  [ -n "$(find "$B/supabase" -name 'rights.sql.gz*' -size +0 2>/dev/null)" ] ||
    DB_FAIL="the rights part could not be written: a database restored from this dump has no grants (scripts/backup_rights.sql)"
  # R2-OPS-1: a WARNING and no failure (the rest of the dump is good, and restore_guards.sql can stand in); the drill fails
  local guards; guards="$(cat "$SELF/backup_guards.sql" 2>/dev/null || true)"
  [ -z "$guards" ] || extra_part guards 0 "$guards"
  [ -n "$(find "$B/supabase" -name 'guards.sql.gz*' -size +0 2>/dev/null)" ] ||
    echo "backup: WARNING no guards part in the dump (scripts/backup_guards.sql): a database restored from it needs" \
         "scripts/restore_guards.sql, or anyone can sign up (docs/ops/backup_restore.md)"
  extra_part cron 0 "select format('select cron.schedule(%L, %L, %L);', jobname, schedule, command)
      || case when coalesce((to_jsonb(j)->>'active')::boolean, true) then ''
              else format(E'\nupdate cron.job set active = false where jobname = %L;', jobname) end
    from cron.job j where jobname like 'kaibot%' order by jobname"
  local auth_q="with c as (select string_agg(quote_ident(column_name), ', ' order by ordinal_position) l
        from information_schema.columns where table_schema = 'auth' and table_name = '%s' and is_generated = 'NEVER'
          and column_name not in (select attname from pg_attribute where attrelid = 'auth.%s'::regclass
                                  and attgenerated <> ''))
    select format('insert into auth.%s (%%s) select %%s from jsonb_populate_record(null::auth.%s, %%L::jsonb)'
                  ' on conflict (id) do nothing;', c.l, c.l, to_jsonb(t)) from auth.%s t, c order by t.id"
  local qs=("$(printf "$auth_q" users users users users users)")
  [ "$(extra_q "select to_regclass('auth.identities') is not null" 2>/dev/null)" = t ] &&
    qs+=("$(printf "$auth_q" identities identities identities identities identities)")
  extra_part auth 1 "${qs[@]}"
  extra_part vault 1 "select format('select vault.create_secret(%L, %L, %L);', decrypted_secret, name,
      coalesce(to_jsonb(s)->>'description', '')) from vault.decrypted_secrets s order by name"
}
if [ "$DB_ON" = 0 ]; then
  echo "backup: database dump off (KAIBOT_BACKUP_DB=0)"
elif [ -z "$PGSVC" ]; then
  DB_WARN="no database dump, not set up: no libpq service (KAIBOT_BACKUP_PGSERVICE or KAIBOT_MIGRATIONS_PGSERVICE; docs/ops/backup_restore.md)"
else
  dump_db
fi
[ -d "$SVC_LOGS" ] && cp -pR "$SVC_LOGS" "$B/service-logs"

# the manifest: sha256 of every file, as `shasum -a 256` / `sha256sum` print it
if command -v shasum >/dev/null 2>&1; then SHA=(shasum -a 256); else SHA=(sha256sum); fi
(cd "$B" && find . -type f ! -name MANIFEST.sha256 | LC_ALL=C sort | sed 's|^\./||' |
  while read -r f; do "${SHA[@]}" "$f"; done) > "$STAGE/MANIFEST.sha256"
mv "$STAGE/MANIFEST.sha256" "$B/MANIFEST.sha256"

ARCHIVE="$DEST/kaibot-$STAMP.tar.gz"
find -H "$DEST" -maxdepth 1 -name 'kaibot-*.tar.gz.part' -type f -mmin +720 -delete  # cut short on an earlier night
# COPYFILE_DISABLE: macOS tar would add ._* files for extended attributes, which the manifest does not list
# Not `tar && mv`: `set -e` does not stop there, so a full disk went on to delete old archives (audit 8, round 11)
if ! COPYFILE_DISABLE=1 tar -czf "$ARCHIVE.part" -C "$STAGE" kaibot || ! mv "$ARCHIVE.part" "$ARCHIVE"; then
  rm -f "$ARCHIVE.part"
  echo "backup FAILED: the archive could not be written in $DEST ($(df -h "$DEST" | awk 'END {print $4}') free);" \
       "no old backup was deleted" >&2
  why archive
  exit 1
fi
# A lost database setting must not count as "never set up": the copies with a dump would age out behind a warning
DB_MARK="$DEST/.db-ok"  # the last archive with a database dump (the day)
if [ -n "$DB_WARN" ] && [ -s "$DB_MARK" ]; then
  DB_FAIL="$DB_WARN; it worked until $(cat "$DB_MARK" 2>/dev/null || echo "an unknown day"). If it was given up on purpose, set KAIBOT_BACKUP_DB=0"; DB_WARN=""
fi
[ -n "$DB_FAIL$DB_WARN" ] || [ ! -d "$B/supabase" ] || date +%F > "$DB_MARK" || echo "backup: note: cannot write $DB_MARK"
[ -z "$OLD_KEPT" ] || printf '%s\n' "$OLD_KEPT" > "$OLD_MARK" || echo "backup: note: cannot write $OLD_MARK"
# not without a database dump: an old archive here may hold the newest one (audit 8, round 13)
[ -n "$DB_FAIL" ] ||
  find -H "$DEST" -maxdepth 1 -name 'kaibot-*.tar.gz' -type f -mtime +"${KEEP:-5}" -print -delete | sed 's/^/deleted old backup: /' ||
  echo "backup: note: the clean-up of $DEST is not complete"
echo "backup: $ARCHIVE ($(du -h "$ARCHIVE" | cut -f1), $(($(wc -l < "$B/MANIFEST.sha256"))) files);" \
     "$(find -H "$DEST" -maxdepth 1 -name 'kaibot-*.tar.gz' | wc -l | tr -d ' ') kept"

# the encrypted off-box copy
DB_RC=0
if [ -n "$DB_FAIL" ]; then echo "database dump FAILED: $DB_FAIL" >&2; DB_RC=1; why database; fi
if [ -n "$DB_WARN" ]; then echo "backup: WARNING $DB_WARN"; DB_RC=3; fi
[ "$DB_RC" != 0 ] || DB_RC="$RUNNER_RC"  # #837: a runner store this user cannot read is a warning, not a failure
[ "$DB_RC" != 0 ] || DB_RC="$REC_RC"
[ "$DB_RC" != 0 ] || DB_RC="$OLD_RC"
[ "$RUNNER_RC" != 1 ] && [ "$REC_RC" != 1 ] || DB_RC=1  # O-12: ... until its third day in a row (above)
offbox_fail() { echo "off-box copy FAILED: $*" >&2; why "${OFFBOX_WHY:-offbox}"; exit 1; }
# O8-4 (#2042): macOS lets a job of launchd into iCloud Drive or onto a disk only when /bin/bash may; Terminal's own
# permission does not count, so the copy works by hand and fails every night with "Operation not permitted"
offbox_denied() {
  OFFBOX_WHY=offbox_permission offbox_fail "macOS does not let this job write to $OFFBOX ($1). The archive is on this" \
    "Mac only. To allow it, once: System Settings > Privacy & Security > Full Disk Access, press +, then Cmd+Shift+G," \
    "type /bin/bash, Open, and switch bash on. Then test it as the nightly job runs it, not from Terminal:" \
    "launchctl kickstart gui/$(id -u)/com.kaibot.daily, and read the last lines of $SVC_LOGS/daily.log"
}
OK_MARK="$DEST/.offbox-ok"  # O-3 (#1551): an off-box copy has been written before (the day and the folder)
if [ -n "$NOT_SET_UP" ]; then  # #890 follow-up: a warning, not a failure, until the owner sets it up
  if [ -s "$OK_MARK" ]; then  # O-3: it worked before; losing it is a failure, never a nightly note
    echo "off-box copy FAILED: it was written until $(cut -d ' ' -f 1 "$OK_MARK") (to $(cut -d ' ' -f 2- "$OK_MARK"))" \
         "and is not set up any more: $NOT_SET_UP; the archive above stays on this Mac only. Sign in to iCloud" \
         "Drive again or put the key back (docs/ops/backup_restore.md); if it was given up on purpose, delete $OK_MARK" >&2
    why offbox
    exit 1
  fi
  echo "backup: WARNING no off-box copy, not set up: $NOT_SET_UP; the archive above stays on this Mac only" \
       "(./scripts/backup_local.sh --setup; docs/ops/backup_restore.md)"
  [ "$DB_RC" = 1 ] && exit 1
  exit 3
fi
[ -z "$OFFBOX_DEFAULT" ] || echo "off-box copy: KAIBOT_BACKUP_OFFBOX_DIR not set, so iCloud Drive (the default): $OFFBOX"
for k in "$AGE_RCPT" "$PASSFILE"; do
  for c in "$REPO" "$RUNNER"; do
    if [ -f "$k" ] && inside "$k" "$c"; then offbox_fail "the key file $k is inside the checkout $c: move it out"; fi
  done
done
for c in "$REPO" "$RUNNER"; do
  if inside "$OFFBOX/x" "$c"; then offbox_fail "the off-box folder $OFFBOX is inside the checkout $c"; fi
done
if ! err="$(mkdir -p "$OFFBOX" 2>&1)"; then
  case "$err" in *"not permitted"*) offbox_denied "Operation not permitted" ;; esac
  offbox_fail "cannot make $OFFBOX (disk not mounted, or no access: docs/ops/backup_restore.md)"
fi
PROBE="$OFFBOX/.kaibot-write-test.part"
if ! err="$( { : > "$PROBE"; } 2>&1)"; then
  case "$err" in
    *"not permitted"*) offbox_denied "Operation not permitted" ;;
    *) offbox_fail "cannot write in $OFFBOX: ${err##*: }" ;;
  esac
fi
rm -f "$PROBE" || true
if [ -f "$AGE_RCPT" ]; then
  command -v age >/dev/null 2>&1 || offbox_fail "$AGE_RCPT is set up but age is not installed (brew install age)"
  OUT="$OFFBOX/kaibot-$STAMP.tar.gz.age"
  age -R "$AGE_RCPT" -o "$OUT.part" "$ARCHIVE" || { rm -f "$OUT.part"; offbox_fail "age could not encrypt"; }
elif [ -f "$PASSFILE" ]; then
  OUT="$OFFBOX/kaibot-$STAMP.tar.gz.enc"
  openssl enc -aes-256-cbc -pbkdf2 -iter 200000 -salt -md sha256 -pass "file:$PASSFILE" -in "$ARCHIVE" \
    -out "$OUT.part" || { rm -f "$OUT.part"; offbox_fail "openssl could not encrypt"; }
else
  offbox_fail "no key: neither $AGE_RCPT nor $PASSFILE exists (./scripts/backup_local.sh --setup); nothing is copied in plain"
fi
WROTE="$(wc -c < "$OUT.part" | tr -d ' ')"
SIZE="$(wc -c < "$ARCHIVE" 2>/dev/null | tr -d ' ')" || offbox_fail "$ARCHIVE went away while it was copied (a second backup at the same time?)"
# macOS refused this rename in iCloud Drive on 9 nights ("Operation not permitted") although the file had just been
# written there: tried again, then copied. A copy without its name is never found by the drill, nor pruned
for try in 1 2 3; do
  mv -f "$OUT.part" "$OUT" 2>/dev/null && break
  [ "$try" = 3 ] || { sleep "${KAIBOT_BACKUP_RETRY_S:-5}"; continue; }
  COPYING="$OUT"  # cut short, it must not stand there under a whole copy's name (the EXIT trap)
  if ! { cp "$OUT.part" "$OUT" && cmp -s "$OUT.part" "$OUT"; }; then
    rm -f "$OUT" "$OUT.part" || true
    offbox_fail "cannot write $OUT: it can be neither renamed nor copied from $(basename "$OUT.part")"
  fi
  COPYING=""
  rm -f "$OUT.part" || true
  echo "backup: note: $(basename "$OUT") could not be renamed in $OFFBOX, so it was copied"
done
# O-3 (#1551): the copy is read back (its size). An encrypted file is always larger than what is in it
[ "$(wc -c < "$OUT" 2>/dev/null | tr -d ' ')" = "$WROTE" ] && [ "$WROTE" -gt "$SIZE" ] ||
  offbox_fail "$OUT reads back as $(wc -c < "$OUT" 2>/dev/null | tr -d ' ' || echo 0) bytes, $WROTE were written for an archive of $SIZE"
# prune by age, never the newest 3 (O-3: copies that stopped syncing must not all age out)
NL='
'
NEWEST="$(cd "$OFFBOX" && ls -1t -- kaibot-*.tar.gz.age kaibot-*.tar.gz.enc 2>/dev/null | head -n 3 || true)"
find -H "$OFFBOX" -maxdepth 1 -type f \( -name 'kaibot-*.tar.gz.age' -o -name 'kaibot-*.tar.gz.enc' \) \
  -mtime +"$OFFBOX_KEEP" -print | while IFS= read -r f; do
    [ -z "$DB_FAIL" ] || continue  # this archive has no database: every copy that may have one stays
    case "$NL$NEWEST$NL" in *"$NL$(basename "$f")$NL"*) continue ;; esac
    if rm -f "$f"; then echo "deleted old off-box copy: $f"; else echo "backup: note: cannot delete $f"; fi
  done || echo "backup: note: the clean-up of $OFFBOX is not complete"
# a copy that never got its name (a refused rename, a run cut short): a newer whole copy is there now
find -H "$OFFBOX" -maxdepth 1 -type f -name 'kaibot-*.part' -mmin +720 -print | while IFS= read -r f; do
  [ -z "$DB_FAIL" ] || continue
  if rm -f "$f"; then echo "deleted unfinished off-box copy: $f"; else echo "backup: note: cannot delete $f"; fi
done || echo "backup: note: the clean-up of $OFFBOX is not complete"
# after the clean-up, so that a nearly full iCloud frees itself
case "$OFFBOX" in
  *"com~apple~CloudDocs"*)
    if command -v brctl >/dev/null 2>&1; then
      left="$(brctl quota 2>/dev/null | grep -Eo '[0-9]+ bytes' | head -n 1 | grep -Eo '[0-9]+' || true)"
      if [ -n "$left" ] && [ "$left" -lt $((2 * WROTE)) ]; then
        offbox_fail "iCloud Drive has $((left / 1048576)) MB left, less than two copies ($((2 * WROTE / 1048576)) MB):" \
                    "the copies stay on this Mac's disk and are not uploaded. Free iCloud space, lower" \
                    "KAIBOT_BACKUP_OFFBOX_KEEP_DAYS or use an external disk (docs/ops/backup_restore.md)"
      fi
      [ -n "$left" ] || echo "backup: note: brctl quota gave no free iCloud space; the upload is not checked"
    else
      echo "backup: note: no brctl here; iCloud Drive's free space and upload are not checked"
    fi
    ;;
esac
mkdir -p "$DEST" && printf '%s %s\n' "$(date +%F)" "$OFFBOX" > "$OK_MARK"
# in iCloud Drive the earlier copies need not stay on this disk too (macOS refuses one that is not uploaded yet)
if [ -n "$OFFBOX_DEFAULT" ] || [[ "$OFFBOX" == *"com~apple~CloudDocs"* ]]; then
  if command -v brctl >/dev/null 2>&1; then
    for f in "$OFFBOX"/kaibot-*.tar.gz.age "$OFFBOX"/kaibot-*.tar.gz.enc; do
      [ "$f" = "$OUT" ] || [ ! -f "$f" ] || brctl evict "$f" >/dev/null 2>&1 || true
    done
  fi
fi
if [ -z "$KEEP" ]; then
  if [ -n "$DB_FAIL" ]; then
    rm -f "$ARCHIVE"
    echo "local archive deleted: the backup is $OUT; earlier ones here stay, they may hold the newest database dump"
  else
    find -H "$DEST" -maxdepth 1 -name 'kaibot-*.tar.gz' -type f ! -newer "$ARCHIVE" -delete ||  # not a later run's
      echo "backup: note: the clean-up of $DEST is not complete"
    echo "local archives deleted: the backup is $OUT"
  fi
fi
echo "off-box copy: $OUT ($(du -h "$OUT" | cut -f1))"
exit "$DB_RC"
