#!/usr/bin/env bash
# A new age key for the backups (docs/ops/backup_restore.md, "The backup key"), for the owner, in Terminal, any time.
#   ./scripts/backup_new_key.sh
# Makes a key pair, puts the PRIVATE key on the clipboard for the Passwords app (or a password manager), and asks for
# it back, unseen. Only when what comes back opens a test file does the PUBLIC key replace the recipients file that
# backup_local.sh encrypts to ($KAIBOT_BACKUP_AGE_RECIPIENTS, default
# ~/Projects/kaibot-secrets/backup_age_recipients.txt); the old one stays beside it as <file>.until-<date>-<time>.
# Stopped at any point before that, nothing has changed.
# The private key is only ever in this process's memory, in pipes and on the clipboard: never in a file, an argument,
# the screen, a log or the shell's history. So no here-document and no here-string may carry it (bash writes those to
# a temporary file), and only builtins (printf) and pipes do. The clipboard is emptied before the paste-back (a saved
# key has to come from the Passwords app, not from the clipboard; when it cannot be emptied, it stops there) and at
# every end. Nothing typed or pasted is shown, and what was pasted too often is thrown away: it never reaches the shell.
# It needs no checkout, no .venv and no engine: it works from any copy of the repository. bash 3.2, BSD tools.
# Exit 0: the new key is in use; 1: nothing was changed.
set -euo pipefail
case "$-" in *x*) echo "backup_new_key: not with bash -x: it would print the key" >&2; exit 1 ;; esac
umask 077
ulimit -c 0 2>/dev/null || true
unset KEY BACK  # never exported, even if the caller had variables of these names
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
RCPT="${KAIBOT_BACKUP_AGE_RECIPIENTS:-}"
if [ -z "$RCPT" ]; then  # as backup_local.sh's `setting`: the environment, else the .env, else the default
  RCPT="$(grep -E '^[[:space:]]*(export[[:space:]]+)?KAIBOT_BACKUP_AGE_RECIPIENTS=' "$ENV_FILE" 2>/dev/null | tail -n 1 || true)"
  RCPT="${RCPT#*=}"; RCPT="${RCPT%% \#*}"
  RCPT="$(printf '%s' "$RCPT" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
  RCPT="${RCPT#\"}"; RCPT="${RCPT%\"}"; RCPT="${RCPT#\'}"; RCPT="${RCPT%\'}"
fi
[ -n "$RCPT" ] || RCPT="$HOME/Projects/kaibot-secrets/backup_age_recipients.txt"
case "$RCPT" in "~/"*) RCPT="$HOME/${RCPT#\~/}" ;; esac

die() { echo "backup_new_key: $*. Nothing was changed." >&2; exit 1; }
{ [ -t 0 ] && [ -t 1 ]; } || die "run it yourself, in Terminal"
for c in age age-keygen; do command -v "$c" >/dev/null 2>&1 || die "$c is not installed (brew install age)"; done
for c in pbcopy pbpaste; do command -v "$c" >/dev/null 2>&1 || die "no $c: this is for the Mac"; done

TMP="" NEW="" USED_CLIP="" TTY="$(stty -g)"
clear_clip() {  # emptied, and seen to be: 1 when the key may still be on it
  printf '' | pbcopy 2>/dev/null || return 1
  [ -z "$KEY" ] || case "$(pbpaste 2>/dev/null || true)" in *"$KEY"*) return 1 ;; esac
}
drain() {  # throw away what was typed or pasted and not read, until a second has passed without any (whole lines or not)
  stty -icanon -echo min 0 time 10 2>/dev/null || return 0
  cat >/dev/null 2>&1 || true
  stty "$TTY" 2>/dev/null && stty -echo 2>/dev/null || true
}
finish() {  # every end, Ctrl-C and a closed window too
  trap '' HUP INT TERM
  set +e  # with the window gone every message fails: the rest is cleaned up all the same
  [ -z "$USED_CLIP" ] || clear_clip ||
    echo "backup_new_key: the clipboard could not be emptied and may hold the key: copy any other text now" >&2
  KEY="" BACK=""
  drain
  stty "$TTY" 2>/dev/null || true
  [ -z "$NEW" ] || rm -f "$NEW"
  [ -z "$TMP" ] || rm -rf "$TMP"
}
KEY="" BACK=""
trap finish EXIT
stty -echo  # until the end, so also between the questions

DIR="$(dirname "$RCPT")"
[ -d "$DIR" ] || mkdir -p "$DIR" || die "cannot make $DIR"
TMP="$(mktemp -d)"
NEW="$(mktemp "$DIR/.new-recipients.XXXXXX")" || die "cannot write in $DIR"

KEY="$(age-keygen 2>/dev/null | grep '^AGE-SECRET-KEY-')" || die "age-keygen made no key"
printf '%s\n' "$KEY" | age-keygen -y > "$NEW" || die "age-keygen gave no public key"
grep -q '^age1' "$NEW" || die "age-keygen gave no public key"
printf 'kaibot' | age -R "$NEW" -o "$TMP/test.age" || die "age could not encrypt with the new key"

USED_CLIP=1
printf '%s' "$KEY" | pbcopy || die "could not put the key on the clipboard"
cat <<EOT

A new key for the backups. It opens every backup made from now on, and nobody can make it again.

Step 1 of 2: SAVE it. The key is on the clipboard now.
  1. Open the app "Passwords" and press + (New Password).
  2. Title:      kaibot backup key
     User name:  kaibot
     Password:   delete what is there, then press Cmd+V
  3. Press Save.
  Do not paste it anywhere else: no chat, no note, no file, not iCloud Drive.

Come back here when it is saved, and press Return.
EOT
IFS= read -r -s BACK || die "stopped"
BACK=""
clear_clip || die "The clipboard could not be emptied, so pasting the key back would not prove that it is saved"
drain  # a key pasted before the clipboard was empty proves nothing either
cat <<'EOT'

Step 2 of 2: PROVE it is saved. The clipboard is empty again.
  In Passwords, open "kaibot backup key" and copy its password.
  Then paste it here with Cmd+V and press Return. You will see nothing: that is right.
EOT
OK="" n=0
while [ "$n" -lt 3 ]; do
  n=$((n + 1))
  IFS= read -r -s BACK || die "stopped"
  BACK="$(printf '%s' "$BACK" | tr -d '[:space:]')"
  if [ "$BACK" = "$KEY" ] &&
     [ "$(printf '%s\n' "$BACK" | age -d -i - -o - "$TMP/test.age" 2>/dev/null || true)" = kaibot ]; then OK=1; break; fi
  BACK=""
  [ "$n" -ge 3 ] || echo "That is not the key. Copy the password of \"kaibot backup key\" again, paste it here, press Return."
done
BACK=""
[ -n "$OK" ] || die "The key did not come back, so it is not used. Delete \"kaibot backup key\" in Passwords and run this again"

OLD=""
if [ -f "$RCPT" ]; then
  OLD="$RCPT.until-$(date +%Y%m%d-%H%M%S)"
  cp -p "$RCPT" "$OLD" || die "could not keep a copy of the old public key"
fi
mv -f "$NEW" "$RCPT" || die "could not write $RCPT"
NEW=""
cat <<EOT

Done. The saved key works, and every backup from now on uses it.
  public key: $RCPT
  ${OLD:+the old public key is kept: $OLD}
No file holds the private key, and the clipboard is emptied now.
Now make a backup and run the restore drill (docs/ops/backup_restore.md, "The backup key").
EOT
