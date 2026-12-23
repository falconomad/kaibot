#!/usr/bin/env bash
# Restore drill (audit 2 ticket 7.5, #715): rebuild the engine and the research runner's state from a backup in a
# temporary folder and check them (scripts/restore_drill.py; docs/ops/backup_restore.md). Read-only towards the
# live install: no engine, watchdog or runner is started, nothing in this checkout's data/ is written.
#   ./scripts/restore_drill.sh                                   the newest local archive
#   ./scripts/restore_drill.sh --ask-key                         ... with its database parts: asks for the age key, unseen
#   ./scripts/restore_drill.sh --offbox --ask-key                the newest encrypted off-box copy
#   (--identity <key file> instead of --ask-key when the key is in a file, on a USB stick for example)
#   ./scripts/restore_drill.sh --archive <file> [--passfile F] [--keep] [--into DIR] [--no-code] [--record FILE]
# The folders come from KAIBOT_BACKUP_DIR and KAIBOT_BACKUP_OFFBOX_DIR (the environment, else the .env), as
# backup_local.sh reads them. It also works from another copy of the repository (a newer main beside the engine's pinned
# release): the live files and the .venv are then the engine's, $KAIBOT_ENGINE_CHECKOUT, ~/Projects/kaibot or
# ~/Library/Kaibo/engine. Exit 0: every check passed; 1: one failed; 2: usage.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
setting() {  # as backup_local.sh: the environment, else the .env, else the default; ~/ is the home folder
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
OFFBOX="$(setting KAIBOT_BACKUP_OFFBOX_DIR "")"
# backup_local.sh's default (#890): iCloud Drive's kaibot-backups when no folder is named and iCloud Drive is there
ICLOUD="$HOME/Library/Mobile Documents/com~apple~CloudDocs"
if [ -z "$OFFBOX" ] && [ -d "$ICLOUD" ]; then OFFBOX="$ICLOUD/kaibot-backups"; fi
PASSFILE="$(setting KAIBOT_BACKUP_PASSFILE "$HOME/Projects/kaibot-secrets/backup.pass")"
ENGINE="${KAIBOT_ENGINE_CHECKOUT:-}"
if [ -z "$ENGINE" ]; then
  ENGINE="$PWD"
  for e in "$HOME/Projects/kaibot" "$HOME/Library/Kaibo/engine"; do  # the second: after the move of #2114
    if [ ! -d "$ENGINE/data/live" ] && [ -d "$e/data/live" ]; then ENGINE="$e"; fi
  done
fi
py=.venv/bin/python; [ -x "$py" ] || py="$ENGINE/.venv/bin/python"; [ -x "$py" ] || py=python3
RUNNER="${KAIBOT_RUNNER_CHECKOUT:-$HOME/Library/Kaibo/runner}"  # after the move (docs/ops/one_kaibo_folder.md)
[ -n "${KAIBOT_RUNNER_CHECKOUT:-}" ] || [ -d "$RUNNER" ] || RUNNER="$HOME/Projects/kaibot-runner"
# #837: the runner's checkout is the daemon's once it is a user of its own, exactly as backup_local.sh finds it. Without
# this the drill of 23 Dec 2026 compared the archive with the old copy in the owner's home, and failed.
RUNNER_DAEMON="${KAIBOT_RUNNER_DAEMON_PLIST:-/Library/LaunchDaemons/com.kaibot.research-runner.plist}"
if [ -z "${KAIBOT_RUNNER_CHECKOUT:-}" ] && [ -f "$RUNNER_DAEMON" ] && command -v plutil >/dev/null 2>&1; then
  RUNNER="$(plutil -extract WorkingDirectory raw -o - "$RUNNER_DAEMON" 2>/dev/null || echo "$RUNNER")"
fi
args=(--backup-dir "$DEST" --passfile "$PASSFILE" --runner-checkout "$RUNNER" --engine-checkout "$ENGINE")
[ -n "$OFFBOX" ] && args+=(--offbox-dir "$OFFBOX")
exec "$py" scripts/restore_drill.py "${args[@]}" "$@"
