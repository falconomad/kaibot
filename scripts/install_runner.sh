#!/usr/bin/env bash
# The research runner's launchd agent on the Mac (docs/ops/research_runner.md), in its OWN checkout.
#   ./scripts/install_runner.sh                      set up the runner's checkout and install (or reinstall)
#                                                    com.kaibot.research-runner, every 15 min; an install that ran in
#                                                    the engine's checkout is moved (its state is copied over)
#   ./scripts/install_runner.sh --uninstall          stop it and remove the plist (data/runner is kept)
#   ./scripts/install_runner.sh --status             loaded? which checkout? the runner's token? the last log lines
#   ./scripts/install_runner.sh --prepare            set up the runner's checkout only (no launchd; works on Linux)
#   ./scripts/install_runner.sh --dry-run --out DIR  write the plist to DIR only (no launchctl; works on Linux)
#   sudo ./scripts/install_runner.sh --daemon --user NAME [--python PATH]
#                                                    #837: move the runner to its own macOS user NAME (a Standard
#                                                    user, not an admin): its own checkout, .venv, secrets folder and
#                                                    token under NAME's home, a launchd DAEMON running as NAME, the
#                                                    owner's agent removed (docs/ops/research_runner.md, "Its own
#                                                    macOS user"). --dry-run --daemon --user NAME --out DIR writes the
#                                                    daemon's plist to DIR only.
#   sudo ./scripts/install_runner.sh --fix-perms --user NAME
#                                                    #837 follow-up (12 Dec 2026): make the runner's stores readable
#                                                    by the owner (group kaibot-trials) and, since #1966, write the
#                                                    runner's own helper.env, both as --daemon does; nothing else
#   ./scripts/install_runner.sh --runner-env SRC OUT write the runner's own .env to OUT from the secrets folder SRC
#                                                    (what --daemon does; only the names its jobs need; works on Linux)
#   ./scripts/install_runner.sh --runner-helper-env SRC OUT
#                                                    the same for the runner's own helper.env (#1966): three names only
# QA-Ops audit (25 Nov 2026): the runner never works in the engine's checkout. Its checkout is
# KAIBOT_RUNNER_CHECKOUT (default ~/Projects/kaibot-runner), a second clone of the same repository; the engine's is
# KAIBOT_ENGINE_CHECKOUT (default: the WorkingDirectory of com.kaibot.engine's plist, else ~/Projects/kaibot).
# In the engine's checkout this script only reads: its origin URL, .venv (linked, never installed into), data/
# (its folders linked, except data/live and data/runner, which are never linked; data/runner is copied once).
# Logs: <runner checkout>/data/runner/runner.log. Never touches com.kaibot.engine, com.kaibot.daily or
# scripts/service.sh.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd -P)"
LABEL=com.kaibot.research-runner
ACTION=install; DRY=0; OUT=""; DAEMON=0; RUSER=""; RPYTHON=""; ENV_SRC=""; ENV_OUT=""
while [ $# -gt 0 ]; do
  case "$1" in
    --uninstall) ACTION=uninstall;; --status) ACTION=status;; --prepare) ACTION=prepare;;
    --dry-run) DRY=1;; --out) OUT="$2"; shift;;
    --daemon) DAEMON=1;; --user) RUSER="$2"; shift;; --python) RPYTHON="$2"; shift;;
    --runner-env) ACTION=runner-env; ENV_SRC="$2"; ENV_OUT="$3"; shift 2;;
    --runner-helper-env) ACTION=runner-helper-env; ENV_SRC="$2"; ENV_OUT="$3"; shift 2;;
    --fix-perms) ACTION=fix-perms;;
    *) sed -n '2,25p' "$0"; exit 2;;
  esac; shift
done
home_of() {  # home_of USER: that user's home folder (Directory Services on macOS, else the passwd entry)
  if command -v dscl >/dev/null 2>&1; then dscl . -read "/Users/$1" NFSHomeDirectory 2>/dev/null | awk '{print $2}'
  else getent passwd "$1" 2>/dev/null | cut -d: -f6; fi
}
# #837: with --daemon this runs as root (sudo) for the owner (SUDO_USER); the engine and the old agent are the owner's
OWNER="$(id -un)"; OHOME="$HOME"
RUNNER_GIVEN="${KAIBOT_RUNNER_CHECKOUT:-}"
if [ "$DAEMON" = 1 ] || [ "$ACTION" = fix-perms ]; then
  [ -n "$RUSER" ] || { echo "install_runner: --$([ "$DAEMON" = 1 ] && echo daemon || echo fix-perms) needs --user NAME (the runner's own macOS user)" >&2; exit 2; }
  [ "$DAEMON" = 0 ] || [ "$ACTION" = install ] || { echo "install_runner: --daemon installs; use --status or --uninstall alone" >&2; exit 2; }
  OWNER="${SUDO_USER:-$OWNER}"; [ "$OWNER" = root ] || OHOME="${KAIBOT_OWNER_HOME:-$(home_of "$OWNER")}"
  RHOME="${KAIBOT_RUNNER_HOME:-$(home_of "$RUSER")}"
  [ -n "$RHOME" ] || { echo "install_runner: no macOS user $RUSER (owner step: System Settings > Users & Groups > Add User > Standard)" >&2; exit 1; }
  export KAIBOT_RUNNER_CHECKOUT="${KAIBOT_RUNNER_CHECKOUT:-$RHOME/Projects/kaibot-runner}"
  OUT="${OUT:-/Library/LaunchDaemons}"
fi
OUT="${OUT:-$HOME/Library/LaunchAgents}"
PLIST="$OUT/$LABEL.plist"
DAEMON_PLIST="/Library/LaunchDaemons/$LABEL.plist"
ENGINE_PLIST="$OHOME/Library/LaunchAgents/com.kaibot.engine.plist"
# data/ of the engine never linked into the runner's data/: the engine's state, the old runner's state, the pins, the auto-release job's state and switch,
# the journal copy for the runner (#1104: read at the engine's path, scripts/share_journal.py)
PRIVATE="live runner RELEASE HOLD release_history.log auto_release AUTO_RELEASE_OFF journal_share"
# what the allowed jobs write under data/ (reports, alarm files, the SEC store): the runner's own copies, cloned
# once from the engine's (APFS clones: no extra space), never links. #873 (audit 3 O-8): NOT the trial registry:
# data/trials.jsonl is linked to the engine's, so hand runs and runner jobs append to one file (under its lock,
# kaibot.evaluation.trials) and every gate count reads the same rows. An install that already has a copy of its
# own keeps it until the owner merges the two (scripts/trial_registry.py compare / union) and removes the copy.
OWN="reports alarm fundamentals"

plist_value() {  # plist_value FILE KEY: a string of a plist, or nothing
  [ -f "$1" ] || return 0
  if command -v plutil >/dev/null 2>&1; then plutil -extract "$2" raw -o - "$1" 2>/dev/null || true
  else python3 -c 'import plistlib, sys; print(plistlib.load(open(sys.argv[1], "rb")).get(sys.argv[2], ""))' \
         "$1" "$2" 2>/dev/null || true; fi
}
canon() {  # an absolute path without links (the folder need not exist yet; its parent is made)
  local p="${1%/}"
  if [ -d "$p" ]; then (cd "$p" && pwd -P); else mkdir -p "$(dirname "$p")"; echo "$(cd "$(dirname "$p")" && pwd -P)/$(basename "$p")"; fi
}
ENGINE="${KAIBOT_ENGINE_CHECKOUT:-$(plist_value "$ENGINE_PLIST" WorkingDirectory)}"
# after the move (docs/ops/one_kaibo_folder.md) both are in ~/Library/Kaibo; before it, in ~/Projects
[ -n "$ENGINE" ] || [ ! -d "$OHOME/Library/Kaibo/engine" ] || ENGINE="$OHOME/Library/Kaibo/engine"
ENGINE="$(canon "${ENGINE:-$OHOME/Projects/kaibot}")"
RUNNER="${KAIBOT_RUNNER_CHECKOUT:-}"
[ -n "$RUNNER" ] || [ ! -d "$HOME/Library/Kaibo/runner" ] || RUNNER="$HOME/Library/Kaibo/runner"
RUNNER="$(canon "${RUNNER:-$HOME/Projects/kaibot-runner}")"
LOG="$RUNNER/data/runner/runner.log"
say() {
  local line; line="$(date -u +%Y-%m-%dT%H:%M:%SZ) install_runner: $*"
  echo "$line"; if [ -d "$RUNNER/data/runner" ] && [ ! -L "$RUNNER/data" ]; then echo "$line" >> "$LOG"; fi
}
die() { echo "install_runner: $*" >&2; exit 1; }

within() {  # within A B: A is B or inside it (by device and inode: macOS folders are case-insensitive)
  local d="$1"
  while :; do
    { [ "$d" = "$2" ] || { [ -e "$d" ] && [ "$d" -ef "$2" ]; }; } && return 0
    [ "$d" = / ] || [ "$d" = . ] && return 1
    d="$(dirname "$d")"
  done
}
within "$RUNNER" "$ENGINE" && die "the runner's checkout ($RUNNER) is or is inside the engine's ($ENGINE): set KAIBOT_RUNNER_CHECKOUT"
within "$ENGINE" "$RUNNER" && die "the engine's checkout ($ENGINE) is inside the runner's ($RUNNER)"
if [ "$DRY" = 0 ] && [ "$ACTION" != prepare ] && [ "$ACTION" != runner-env ] && [ "$ACTION" != runner-helper-env ] &&
   [ "$ACTION" != fix-perms ] &&
   [ "$(uname -s)" != Darwin ]; then
  echo "launchd is macOS only (use --prepare, or --dry-run --out DIR)"; exit 1
fi

py() {  # a Python for the small checks here: the engine's .venv (python.org's), else python3
  if [ -x "$ENGINE/.venv/bin/python" ]; then "$ENGINE/.venv/bin/python" "$@"; else python3 "$@"; fi
}
lock_free() {  # lock_free FILE: no runner tick holds it (a non-blocking flock, released at once)
  [ -e "$1" ] || return 0
  py -c 'import fcntl, os, sys
fd = os.open(sys.argv[1], os.O_RDWR)
try:
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
except BlockingIOError:
    sys.exit(1)' "$1"
}

own_venv() {  # #837: $RUNNER/.venv of its own from the hash-locked requirements-ml.txt (research + ml extras)
  local py="${KAIBOT_RUNNER_PYTHON:-python3}"
  if [ -L "$RUNNER/.venv" ]; then
    rm "$RUNNER/.venv"; echo "install_runner: removed the .venv link to the engine's (#837: a .venv of its own)"
  fi
  if [ ! -x "$RUNNER/.venv/bin/python" ]; then
    "$py" -m venv "$RUNNER/.venv" || die "could not make $RUNNER/.venv with $py"
    echo "install_runner: made $RUNNER/.venv with $py"
  fi
  "$RUNNER/.venv/bin/pip" install -q --disable-pip-version-check --require-hashes -r "$RUNNER/requirements-ml.txt" \
    || die "pip could not install $RUNNER/requirements-ml.txt into $RUNNER/.venv"
  echo "install_runner: $RUNNER/.venv holds requirements-ml.txt (its own; the engine's .venv is not used)"
}

prepare() {  # the runner's own checkout: clone (or update when clean on main), .venv, data/ links, state copied
  if [ ! -e "$RUNNER" ]; then
    local url; url="$(git -C "$ENGINE" remote get-url origin 2>/dev/null || echo https://github.com/falconomad/kaibot.git)"
    git clone --quiet --branch main "$url" "$RUNNER"
    RUNNER="$(canon "$RUNNER")"
    echo "install_runner: cloned $url into $RUNNER (main @ $(git -C "$RUNNER" rev-parse --short HEAD))"
  elif ! git -C "$RUNNER" rev-parse --is-inside-work-tree >/dev/null 2>&1 \
       || [ "$(cd "$RUNNER" && git rev-parse --show-toplevel)" != "$RUNNER" ]; then
    die "$RUNNER exists and is not a git checkout of its own: move it away or set KAIBOT_RUNNER_CHECKOUT"
  elif [ "$(git -C "$RUNNER" rev-parse --abbrev-ref HEAD)" = main ] && [ -z "$(git -C "$RUNNER" status --porcelain)" ]; then
    git -C "$RUNNER" pull --ff-only --quiet || echo "install_runner: could not pull $RUNNER; using what is there"
  else
    echo "install_runner: $RUNNER is not clean main: not pulled (the runner pauses until it is clean)"
  fi
  mkdir -p "$RUNNER/data"
  [ -L "$RUNNER/data" ] && die "$RUNNER/data is a link: the runner keeps a data/ of its own (remove the link)"
  if [ "${KAIBOT_RUNNER_OWN_VENV:-0}" = 1 ]; then  # #837: the runner's user has a .venv of its own, never a link
    own_venv
  elif [ ! -e "$RUNNER/.venv" ] && [ ! -L "$RUNNER/.venv" ]; then
    if [ -x "$ENGINE/.venv/bin/python" ]; then
      ln -s "$ENGINE/.venv" "$RUNNER/.venv"
      echo "install_runner: .venv -> $ENGINE/.venv (shared; the runner never installs into it)"
    else
      echo "install_runner: no $ENGINE/.venv to share: make $RUNNER/.venv (python3 -m venv .venv &&" \
           ".venv/bin/pip install --require-hashes -r requirements-research.txt)"
    fi
  fi
  # the old install's state (done jobs, logs, pause) moves with the runner, once; never while a tick runs there
  local old="$ENGINE/data/runner"
  if [ -f "$old/done.json" ] && [ ! -f "$RUNNER/data/runner/done.json" ]; then
    lock_free "$old/runner.lock" || die "a runner tick is running in $ENGINE right now: try again once it ends" \
                                        "(tail $old/runner.log)"
    mkdir -p "$RUNNER/data/runner"
    cp -Rp "$old/." "$RUNNER/data/runner/"
    rm -f "$RUNNER/data/runner/runner.lock" "$RUNNER/data/runner/sec.lock"
    echo "install_runner: copied the runner's state from $old ($(py -c 'import json, sys
print(len(json.load(open(sys.argv[1]))))' "$RUNNER/data/runner/done.json") done jobs); the old copy is left as it was"
  fi
  mkdir -p "$RUNNER/data/runner"
  local n src
  for n in $OWN; do
    src="$ENGINE/data/$n"
    if [ ! -e "$RUNNER/data/$n" ] && [ ! -L "$RUNNER/data/$n" ] && [ -e "$src" ]; then
      cp -Rpc "$src" "$RUNNER/data/$n" 2>/dev/null || { rm -rf "$RUNNER/data/$n"; cp -Rp "$src" "$RUNNER/data/$n"; }
      echo "install_runner: data/$n copied from the engine's checkout (the runner's own from now on)"
    fi
  done
  local linked=0
  for src in "$ENGINE"/data/*; do
    [ -e "$src" ] || continue
    n="$(basename "$src")"
    case " $PRIVATE $OWN " in *" $n "*) continue;; esac
    if [ ! -e "$RUNNER/data/$n" ] && [ ! -L "$RUNNER/data/$n" ]; then
      ln -s "$src" "$RUNNER/data/$n"; linked=$((linked + 1))
    fi
  done
  [ "$linked" = 0 ] || echo "install_runner: linked $linked folder(s) of $ENGINE/data into $RUNNER/data (read by the jobs)"
  if [ -f "$RUNNER/data/trials.jsonl" ] && [ ! -L "$RUNNER/data/trials.jsonl" ]; then
    echo "install_runner: WARNING: $RUNNER/data/trials.jsonl is a copy of its own, not the engine's registry (#873)." \
         "Merge and link it: .venv/bin/python scripts/trial_registry.py compare $ENGINE/data/trials.jsonl" \
         "$RUNNER/data/trials.jsonl; then union --into $ENGINE/data/trials.jsonl $RUNNER/data/trials.jsonl --yes;" \
         "then move the runner's copy aside and run this script again (docs/ops/research_runner.md)"
  fi
}

case "$ACTION" in
  uninstall)
    if [ -f "$DAEMON_PLIST" ]; then  # #837: the daemon needs root
      [ "$(id -u)" = 0 ] || die "the runner is a daemon ($DAEMON_PLIST): sudo $0 --uninstall"
      launchctl bootout "system/$LABEL" 2>/dev/null || true
      rm -f "$DAEMON_PLIST"; say "uninstalled the daemon $LABEL (the runner's user, its home and data/runner kept)"; exit 0
    fi
    launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    say "uninstalled $LABEL (data/runner kept)"; exit 0;;
  status)
    if [ -f "$DAEMON_PLIST" ]; then  # #837: the daemon of the runner's own user
      PLIST="$DAEMON_PLIST"
      echo "runner user: $(plist_value "$PLIST" UserName) (daemon $DAEMON_PLIST)"
      launchctl print "system/$LABEL" 2>/dev/null | grep -E 'state|last exit|run interval' || echo "$LABEL is not loaded"
      [ ! -f "$HOME/Library/LaunchAgents/$LABEL.plist" ] ||
        echo "WARNING: $HOME/Library/LaunchAgents/$LABEL.plist is there too: two runners (sudo $0 --daemon --user ... removes it)"
    else
      launchctl print "gui/$(id -u)/$LABEL" 2>/dev/null | grep -E 'state|last exit|run interval' || echo "$LABEL is not loaded"
    fi
    used="$(plist_value "$PLIST" WorkingDirectory)"
    echo "runner checkout: ${used:-none (no plist at $PLIST)}"
    echo "engine checkout: $ENGINE"
    if [ -n "$used" ] && within "$used" "$ENGINE"; then
      echo "WARNING: the runner still runs in the ENGINE's checkout (it refuses every tick): ./scripts/install_runner.sh"
    elif [ -n "$used" ]; then
      echo "runner main @ $(git -C "$used" rev-parse --short HEAD 2>/dev/null || echo '?')" \
           "on $(git -C "$used" rev-parse --abbrev-ref HEAD 2>/dev/null || echo '?');" \
           ".venv -> $(readlink "$used/.venv" 2>/dev/null || echo 'its own')"
      LOG="$used/data/runner/runner.log"
    fi
    if [ -f "$DAEMON_PLIST" ]; then  # #837: the token is in the runner's own folder, which only that user can read
      u="$(plist_value "$DAEMON_PLIST" UserName)"
      echo "runner token: in ~$u/Projects/kaibot-secrets (only $u can read it): sudo -u $u -H $used/scripts/runner_token.sh --check"
      tail -n 20 "$LOG" 2>/dev/null || true; exit 0
    fi
    # #711: the runner's own token. Product (26 Nov 2026): with no token file at all (and none ever used), the runner
    # still uses this user's gh login, with a WARNING each tick; once a token was used, never again
    TOKEN_FILE="${KAIBOT_RUNNER_GH_TOKEN_FILE:-$HOME/Projects/kaibot-secrets/runner_gh_token}"
    if [ ! -e "$TOKEN_FILE" ] && [ ! -L "$TOKEN_FILE" ]; then
      if [ -f "$RUNNER/data/runner/runner_token_in_use" ]; then
        echo "runner token: MISSING after it was in use: nothing is pushed or posted (./scripts/runner_token.sh --install)"
      else
        echo "runner token: WARNING owner login in use; install runner token (./scripts/runner_token.sh --install)"
      fi
    else
      bash "$HERE/scripts/runner_token.sh" --check 2>&1 | sed 's/^/runner token: /' ||
        echo "runner token: REFUSED: nothing is pushed or posted until it is fixed (./scripts/runner_token.sh --check)"
    fi
    tail -n 20 "$LOG" 2>/dev/null || true; exit 0;;
esac

# #837 decision 1 (Product, 8 Dec 2026; docs/ops/research_runner.md): the runner's user has a secrets folder of its
# own, ~<runner>/Projects/kaibot-secrets (700), with a .env holding ONLY what the allow-listed `env` jobs need:
# SEC_USER_AGENT and FRED_API_KEY (the owner's .env), ALPHAVANTAGE_API_KEY and the DATA pair of the second, empty paper
# account (data.env, #712) under the names the fetchers read (ALPACA_API_KEY / ALPACA_API_SECRET). Never the engine's
# trading pair, never a Supabase key, never anything else. No value is printed.
# #1966 (Product, 22 Dec 2026) reverses one half of that decision: the runner's user also gets a helper.env of its own
# (write_runner_helper_env), because most of its jobs sign in as the helper. Never the service key; the owner's own
# helper.env stays closed to it.
pick() {  # pick FILE NAME [AS]: the last NAME=value line of FILE, as AS=value (nothing on a miss)
  [ -f "$1" ] || return 0
  local line
  line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?$2=" "$1" 2>/dev/null | tail -n 1)" || return 0
  [ -n "$line" ] || return 0
  line="${line#"${line%%[![:space:]]*}"}"; line="${line#export}"; line="${line#"${line%%[![:space:]]*}"}"
  printf '%s=%s\n' "${3:-$2}" "${line#"$2="}"
}
write_runner_env() {  # write_runner_env SRC_DIR OUT
  local src="$1" out="$2" tmp av data_key trade_key names
  tmp="$(mktemp "$out.XXXXXX")"; chmod 600 "$tmp"
  av="$(pick "$src/data.env" ALPHAVANTAGE_API_KEY)"; [ -n "$av" ] || av="$(pick "$src/.env" ALPHAVANTAGE_API_KEY)"
  data_key="$(pick "$src/data.env" ALPACA_DATA_KEY ALPACA_API_KEY)"
  trade_key="$(pick "$src/.env" ALPACA_API_KEY)"
  {
    echo "# The research runner's own .env (#837), written by install_runner.sh; rewritten at each install."
    echo "# Only the names the allow-listed jobs need. Never the engine's trading pair or a Supabase key."
    pick "$src/.env" SEC_USER_AGENT
    pick "$src/.env" FRED_API_KEY
    [ -z "$av" ] || printf '%s\n' "$av"
    if [ -n "$data_key" ] && [ "$data_key" != "$trade_key" ]; then
      printf '%s\n' "$data_key"; pick "$src/data.env" ALPACA_DATA_SECRET ALPACA_API_SECRET
    fi
  } > "$tmp"
  mv "$tmp" "$out"
  names="$(grep -v '^#' "$out" | cut -d= -f1 | tr '\n' ' ')"
  echo "install_runner: wrote $out (mode 600) with: ${names:-nothing}"
  if [ -n "$data_key" ] && [ "$data_key" = "$trade_key" ]; then
    echo "install_runner: WARNING data.env's ALPACA_DATA_KEY is the engine's trading key: left out (#712: a second, empty paper account)"
  elif [ -z "$data_key" ]; then
    echo "install_runner: no data pair (no $src/data.env, owner step B3): the Alpaca fetch jobs say so and fetch nothing;" \
         "run this again once data.env exists"
  fi
}

HELPER_NAMES="SUPABASE_PUBLISHABLE_KEY SUPABASE_HELPER_EMAIL SUPABASE_HELPER_PASSWORD"
is_publishable() {  # stdin: the line's value. True only for a key the dashboard could ship: sb_publishable_..., or the
                    # old anon JWT. A secret key under the publishable key's name is not one (by its value, not its name)
  py -c 'import base64, json, sys
v = sys.stdin.read().split(" #")[0].strip().strip("\"").strip("\x27")
if v.startswith("sb_publishable_"):
    sys.exit(0)
try:
    p = v.split(".")[1]
    role = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).get("role")
except Exception:
    role = None
sys.exit(0 if role == "anon" else 1)'
}
is_secret() {  # stdin: a line's value. True when it holds a secret key anywhere: sb_secret_..., or a service_role JWT
  py -c 'import base64, json, re, sys
v = sys.stdin.read()
if "sb_secret_" in v:
    sys.exit(0)
for p in re.findall(r"[A-Za-z0-9_-]+\.([A-Za-z0-9_-]+)\.", v):
    try:
        if json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4))).get("role") == "service_role":
            sys.exit(0)
    except Exception:
        pass
sys.exit(1)'
}
write_runner_helper_env() {  # write_runner_helper_env SRC_DIR OUT [USER]: 0 written, 1 refused, 2 no source file
  local src="$1/helper.env" out="$2" owner="${3:-}" tmp n line
  [ -f "$src" ] || { echo "install_runner: WARNING no $src: the runner gets no helper.env, so its helper jobs fail (docs/ops/helper_role.md)"; return 2; }
  if [ -L "$out" ] || [ -d "$out" ]; then echo "install_runner: $out is a link or a folder: not written" >&2; return 1; fi
  if grep -Eq "^[[:space:]]*(export[[:space:]]+)?[A-Z_]*SERVICE[A-Z_]*=[[:space:]]*[^[:space:]]" "$src"; then
    echo "install_runner: $src names a service key: the runner's helper.env is not written (take that line out)" >&2; return 1
  fi
  for n in $HELPER_NAMES; do
    line="$(pick "$src" "$n")"; line="${line#"$n="}"
    case "$line" in ""|'""'*|"''"*|" "*) echo "install_runner: $src has no $n: the runner's helper.env is not written" >&2; return 1;; esac
    if printf '%s\n' "$line" | is_secret; then  # by its value: a service key pasted on the password line, say
      echo "install_runner: the value of $n in $src is a service key: the runner's helper.env is not written" >&2; return 1
    fi
  done
  if ! pick "$src" SUPABASE_PUBLISHABLE_KEY | sed 's/^[^=]*=//' | is_publishable; then
    echo "install_runner: the SUPABASE_PUBLISHABLE_KEY in $src is not a publishable key (a service key?): the runner's helper.env is not written" >&2
    return 1
  fi
  for n in ALPACA_API_KEY ALPACA_SECRET ALPACA_API_SECRET; do
    [ -z "$(pick "$src" "$n")" ] || echo "install_runner: WARNING $src still holds $n: left out (#712: take it out of that file)"
  done
  tmp="$(mktemp "$out.XXXXXX")" || return 1
  chmod 600 "$tmp"
  {
    echo "# The research runner's own helper.env (#1966), written by install_runner.sh; rewritten at each install."
    for n in $HELPER_NAMES; do pick "$src" "$n"; done
  } > "$tmp"
  if [ -n "$owner" ] && ! chown -h "$owner" "$tmp"; then rm -f "$tmp"; return 1; fi
  mv "$tmp" "$out" || { rm -f "$tmp"; return 1; }
  echo "install_runner: wrote $out (mode 600) with: $HELPER_NAMES"
}
runner_helper_env() {  # the owner's helper.env -> the runner's, in its own secrets folder (700), owned by it
  local rsec="$RHOME/Projects/kaibot-secrets" osec="$OHOME/Projects/kaibot-secrets"
  if [ "$osec" -ef "$rsec" ]; then echo "install_runner: the runner is $OWNER's own user: helper.env stays as it is"; return 0; fi
  [ -d "$rsec" ] || install -d -m 700 -o "$RUSER" "$rsec" || return 1
  write_runner_helper_env "$osec" "$rsec/helper.env" "$RUSER"
}

if [ "$ACTION" = runner-helper-env ]; then
  [ -n "$ENV_SRC" ] && [ -n "$ENV_OUT" ] || { echo "install_runner: --runner-helper-env SRC_DIR OUT" >&2; exit 2; }
  write_runner_helper_env "$ENV_SRC" "$ENV_OUT"; exit $?
fi
if [ "$ACTION" = runner-env ]; then
  [ -n "$ENV_SRC" ] && [ -n "$ENV_OUT" ] || { echo "install_runner: --runner-env SRC_DIR OUT" >&2; exit 2; }
  write_runner_env "$ENV_SRC" "$ENV_OUT"; exit 0
fi
xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g' -e 's/[|\\]/\\&/g'; }
write_plist() {
  local template="$RUNNER/ops/runner/$LABEL.plist"
  [ -f "$template" ] || template="$HERE/ops/runner/$LABEL.plist"
  local run_path="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
  mkdir -p "$OUT"
  local home="$HOME"; [ "$DAEMON" = 0 ] || home="$RHOME"
  sed -e "s|__REPO__|$(xml "$RUNNER")|g" -e "s|__ENGINE__|$(xml "$ENGINE")|g" -e "s|__HOME__|$(xml "$home")|g" \
      -e "s|__PATH__|$(xml "$run_path")|g" "$template" > "$PLIST.tmp"
  if [ "$DAEMON" = 1 ]; then  # #837: a daemon (it runs while nobody is logged in) as the runner's own user only
    awk -v u="$(xml "$RUSER")" '{print} /<key>Label<\/key>/ {print "\t<key>UserName</key><string>" u "</string>"}' \
      "$PLIST.tmp" > "$PLIST.tmp2" && mv "$PLIST.tmp2" "$PLIST.tmp"
    grep -q "<key>UserName</key>" "$PLIST.tmp" || die "could not write UserName into the daemon's plist"
  fi
  mv "$PLIST.tmp" "$PLIST"
}

# #837 (audit 3 O-5, O-8): the runner as its own macOS user. Root (sudo) on macOS, for the owner. Steps, in order:
# 1 the owner's folders (secrets 700; the engine's checkout not writable by group or others, except the trial
# registry, shared through the group kaibot-trials: decision 3); 2 the runner's own secrets folder and .env
# (decision 1) and its token; 3 the old agent stopped and its plist moved out of LaunchAgents (put back if a later
# step fails); 4 the runner's checkout under its home, with the old install's state; 5 --prepare AS the runner's user
# with a .venv of its own; 6 the checks as the runner's user (runner_isolation_check.py must pass; the journal read
# of decision 2 and the token are reported); 7 the daemon, loaded. Never touches com.kaibot.engine or the engine.
GROUP="${KAIBOT_RUNNER_GROUP:-kaibot-trials}"
# #837 follow-up (12 Dec 2026): the owner's nightly backup (backup_local.sh, run as the owner) copies the runner's
# stores. They belong to the runner's user and new files are often written 600 (done.json through mkstemp), so the
# owner could not read them and the backup stopped. The stores below become readable (never writable) by the group
# $GROUP (the owner and the runner's user): group and mode now, and on macOS an inherited ACL entry so a file the
# runner writes later is readable too. Only the runner's own files are opened up; nothing of the owner's is (the
# isolation check still runs as the runner's user). data/runner itself: the group may enter it (no listing) and read
# the files right in it (done.json, runner.log*), never its folders (gh/, the runner's gh config).
RO_FILE="read,readattr,readextattr,readsecurity"
acl_set() {  # acl_set ENTRY PATH: one ACL entry on PATH, never twice (macOS only)
  chmod -a "$1" "$2" 2>/dev/null || true
  chmod +a "$1" "$2"
}
runner_perms() {
  local d n p mac=0
  [ "$(uname -s)" = Darwin ] && mac=1
  [ -d "$RUNNER/data" ] || { echo "install_runner: no $RUNNER/data yet: nothing to make readable"; return 0; }
  [ ! -L "$RUNNER/data" ] || die "$RUNNER/data is a link: not changed"
  if [ "$mac" = 1 ]; then  # in, without listing: the checkout and its data/ (a clone is usually 755 already)
    acl_set "group:$GROUP allow search" "$RUNNER"; acl_set "group:$GROUP allow search" "$RUNNER/data"
  fi
  for n in $OWN runner/logs; do
    p="$RUNNER/data/$n"
    { [ -d "$p" ] && [ ! -L "$p" ]; } || continue
    find "$p" \( -type d -o -type f \) -exec chgrp "$GROUP" {} + -exec chmod g+rX {} +
    if [ "$mac" = 1 ]; then
      find "$p" -type d | while IFS= read -r d; do
        acl_set "group:$GROUP allow list,search,readattr,readextattr,readsecurity,directory_inherit" "$d"
        acl_set "group:$GROUP allow $RO_FILE,file_inherit,directory_inherit" "$d"
      done
    fi
  done
  for n in trials.jsonl holdout_access.jsonl; do  # the second: R9-ENGINE-1
    if [ -f "$RUNNER/data/$n" ] && [ ! -L "$RUNNER/data/$n" ]; then
      chgrp "$GROUP" "$RUNNER/data/$n"; chmod g+r "$RUNNER/data/$n"
    fi
  done
  p="$RUNNER/data/runner"
  if [ -d "$p" ] && [ ! -L "$p" ]; then
    chgrp "$GROUP" "$p"; chmod g+x "$p"
    find "$p" -maxdepth 1 -type f \( -name done.json -o -name '*.log' -o -name '*.log.[0-9]*' \) \
      -exec chgrp "$GROUP" {} + -exec chmod g+r {} +
    if [ "$mac" = 1 ]; then
      acl_set "group:$GROUP allow search" "$p"
      acl_set "group:$GROUP allow $RO_FILE,file_inherit,limit_inherit" "$p"
    fi
  fi
  echo "install_runner: the runner's stores in $RUNNER/data (reports/, alarm/, fundamentals/, runner/logs/, trials.jsonl, holdout_access.jsonl, runner/done.json," \
       "runner/*.log) are readable by the group $GROUP$([ "$mac" = 1 ] && echo ', new files too (ACL)'); nothing writable"
}
as_runner() { sudo -u "$RUSER" -H "$@"; }
AGENT_MOVED=""
put_agent_back() {
  [ -n "$AGENT_MOVED" ] || return 0
  mv "$AGENT_MOVED" "$OHOME/Library/LaunchAgents/$LABEL.plist" &&
    launchctl bootstrap "gui/$(id -u "$OWNER")" "$OHOME/Library/LaunchAgents/$LABEL.plist" 2>/dev/null || true
  echo "install_runner: the owner's agent is back as it was (nothing else of the old install was changed)" >&2
}
fail() { echo "install_runner: $*" >&2; put_agent_back; exit 1; }
daemon_install() {
  [ "$(id -u)" = 0 ] || die "--daemon makes a launchd daemon and sets folder modes: run it with sudo"
  [ "$(uname -s)" = Darwin ] || die "--daemon is macOS only (--dry-run --daemon --user NAME --out DIR writes the plist)"
  local ruid ouid osec rsec agent old py
  ruid="$(id -u "$RUSER" 2>/dev/null)" || die "no macOS user $RUSER"
  { [ "$RUSER" != root ] && [ "$ruid" != 0 ]; } || die "the runner's user may not be root"
  [ "$RUSER" != "$OWNER" ] || die "the runner's user must be a user of its own, not $OWNER"
  if dseditgroup -o checkmember -m "$RUSER" admin >/dev/null 2>&1; then
    die "$RUSER is an administrator: make it a Standard user (System Settings > Users & Groups)"
  fi
  ouid="$(id -u "$OWNER")"
  [ -d "$ENGINE/.git" ] || die "no engine checkout at $ENGINE (KAIBOT_ENGINE_CHECKOUT)"
  [ ! -L "$ENGINE/data/trials.jsonl" ] || die "$ENGINE/data/trials.jsonl is a link: the engine's registry must be a file"
  cd /
  # 1 (and decision 3: the one shared file, set again at once after the chmod, so a running tick keeps appending)
  osec="$OHOME/Projects/kaibot-secrets"
  [ ! -d "$osec" ] || chmod 700 "$osec"
  dseditgroup -o read "$GROUP" >/dev/null 2>&1 || dseditgroup -o create -r "Kaibot trial registry (#837)" "$GROUP"
  dseditgroup -o edit -a "$OWNER" -t user "$GROUP"; dseditgroup -o edit -a "$RUSER" -t user "$GROUP"
  chmod -R go-w "$ENGINE"
  local f
  for f in trials.jsonl trials.jsonl.lock; do
    [ -e "$ENGINE/data/$f" ] || { touch "$ENGINE/data/$f"; chown "$OWNER" "$ENGINE/data/$f"; }
    chgrp "$GROUP" "$ENGINE/data/$f"; chmod 660 "$ENGINE/data/$f"
  done
  echo "install_runner: $osec is 700; $ENGINE is not writable by group or others, except data/trials.jsonl and its" \
       ".lock: group $GROUP ($OWNER, $RUSER), mode 660 (the one shared trial registry, #873)"
  # 2
  mkdir -p "$RHOME/Projects"; chown "$RUSER" "$RHOME/Projects"; chmod 755 "$RHOME/Projects"
  rsec="$RHOME/Projects/kaibot-secrets"
  install -d -m 700 -o "$RUSER" "$rsec"
  write_runner_env "$osec" "$rsec/.env"
  chown "$RUSER" "$rsec/.env"
  runner_helper_env || echo "install_runner: WARNING no helper.env for $RUSER (above): the helper jobs fail until" \
                            "it is there: sudo $0 --fix-perms --user $RUSER"
  if [ ! -e "$rsec/runner_gh_token" ] && [ -f "$osec/runner_gh_token" ] && [ ! -L "$osec/runner_gh_token" ]; then
    install -m 600 -o "$RUSER" "$osec/runner_gh_token" "$rsec/runner_gh_token"
    echo "install_runner: the runner's GitHub token copied to $rsec/runner_gh_token (the owner's copy may be deleted)"
  fi
  # 3
  agent="$OHOME/Library/LaunchAgents/$LABEL.plist"
  old="$(plist_value "$agent" WorkingDirectory)"; [ -n "$old" ] || [ ! -d "$OHOME/Library/Kaibo/runner" ] || old="$OHOME/Library/Kaibo/runner"
  old="${old:-$OHOME/Projects/kaibot-runner}"
  lock_free "$old/data/runner/runner.lock" || die "a runner tick is running in $old right now: try again once it ends"
  launchctl bootout "gui/$ouid/$LABEL" 2>/dev/null || true
  if [ -f "$agent" ]; then
    AGENT_MOVED="$OHOME/Library/$LABEL.plist.before-837"; mv "$agent" "$AGENT_MOVED"
    echo "install_runner: the owner's agent stopped; its plist moved to $AGENT_MOVED"
  fi
  # 4
  if [ ! -e "$RUNNER" ]; then
    local url; url="$(git -c safe.directory="$ENGINE" -C "$ENGINE" remote get-url origin 2>/dev/null || echo https://github.com/falconomad/kaibot.git)"
    as_runner git clone --quiet --branch main "$url" "$RUNNER" || fail "could not clone $url into $RUNNER"
  fi
  if [ ! -f "$RUNNER/data/runner/done.json" ] && [ -f "$old/data/runner/done.json" ] && ! [ "$old" -ef "$RUNNER" ]; then
    local n; mkdir -p "$RUNNER/data"
    for n in runner $OWN; do
      if [ -d "$old/data/$n" ] && [ ! -L "$old/data/$n" ] && [ ! -e "$RUNNER/data/$n" ]; then cp -Rp "$old/data/$n" "$RUNNER/data/$n"; fi
    done
    rm -rf "$RUNNER/data/runner/gh"; rm -f "$RUNNER/data/runner/runner.lock" "$RUNNER/data/runner/sec.lock"
    chown -R "$RUSER" "$RUNNER/data"
    echo "install_runner: the old install's state and outputs copied from $old (it is left as it was)"
  fi
  # 5
  py="${RPYTHON:-$("$ENGINE/.venv/bin/python" -c 'import sys; print(sys._base_executable)' 2>/dev/null || true)}"
  { [ -n "$py" ] && as_runner "$py" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; } ||
    fail "no Python 3.12+ that $RUSER can run (${py:-none found}): --python PATH"
  as_runner env KAIBOT_ENGINE_CHECKOUT="$ENGINE" KAIBOT_RUNNER_CHECKOUT="$RUNNER" KAIBOT_RUNNER_OWN_VENV=1 \
    KAIBOT_RUNNER_PYTHON="$py" bash "$HERE/scripts/install_runner.sh" --prepare || fail "--prepare as $RUSER failed"
  # 6
  as_runner "$py" "$RUNNER/scripts/runner_isolation_check.py" --engine "$ENGINE" --secrets "$osec" ||
    fail "the isolation check above has a FAIL line: the daemon is not loaded"
  journal_read() {  # journal_read FILE: the Gate C job's own read (read-only open, backup API) as the runner's user
    as_runner "$py" -c 'import sqlite3, sys, tempfile, os
src = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
with tempfile.TemporaryDirectory() as t:
    dst = sqlite3.connect(os.path.join(t, "j.sqlite"))
    src.backup(dst)
    dst.close()' "$1" 2>/dev/null
  }
  if journal_read "$ENGINE/data/live/journal.sqlite"; then
    echo "install_runner: journal read as $RUSER: OK (decision 2: the Gate C job copies it read-only)"
  else
    # #1104: the owner's daily job shares a copy (data/journal_share, group kaibot-trials, 640); the first one now
    sudo -u "$OWNER" -H "$py" "$ENGINE/scripts/share_journal.py" --data "$ENGINE/data" | sed 's/^/install_runner: /' || true
    if journal_read "$ENGINE/data/journal_share/journal.sqlite"; then
      echo "install_runner: journal read as $RUSER: the journal itself FAILED, its daily copy data/journal_share OK" \
           "(decision 2: the Gate C job reads the copy, rewritten by the owner's daily job; #1104)"
    else
      echo "install_runner: WARNING journal read as $RUSER: FAILED, and no readable copy in data/journal_share" \
           "(the Gate C job stops before its hold-out read until one is there; #1104)"
    fi
  fi
  as_runner env KAIBOT_RUNNER_GH_TOKEN_FILE="$rsec/runner_gh_token" bash "$RUNNER/scripts/runner_token.sh" --check 2>&1 |
    sed 's/^/runner token: /' || echo "runner token: not usable yet: results stay in data/runner/out until it is (runner_token.sh --install as $RUSER)"
  # 7
  mkdir -p "$RUNNER/data/runner"; chown -R "$RUSER" "$RUNNER/data/runner"
  [ -x "$RUNNER/.venv/bin/python" ] || fail "no $RUNNER/.venv/bin/python"
  launchctl bootout "system/$LABEL" 2>/dev/null || true
  write_plist; chown root:wheel "$PLIST"; chmod 644 "$PLIST"
  plutil -lint "$PLIST" >/dev/null || fail "the daemon's plist does not parse"
  launchctl bootstrap system "$PLIST" || fail "launchctl could not load $PLIST"
  AGENT_MOVED=""
  say "installed the daemon $LABEL as $RUSER: every 15 minutes from $RUNNER (engine checkout $ENGINE, read only)"
  chown "$RUSER" "$LOG" 2>/dev/null || true
  runner_perms || echo "install_runner: WARNING the runner's stores could not all be made readable by $GROUP" \
                       "(the owner's backup warns about what it cannot read): sudo $0 --fix-perms --user $RUSER"
  as_runner "$RUNNER/.venv/bin/python" "$RUNNER/scripts/research_runner.py" --check --no-pull ||
    echo "install_runner: queue.yaml has jobs that will be rejected (see above)"
  exit 0
}

if [ "$DRY" = 1 ]; then write_plist; echo "wrote $PLIST for $RUNNER (dry run, nothing loaded)"; exit 0; fi
[ "$DAEMON" = 0 ] || daemon_install
if [ "$ACTION" = fix-perms ]; then  # #837 follow-up: the stores readable by the owner's backup, and helper.env (#1966)
  if [ "$(uname -s)" = Darwin ]; then
    [ "$(id -u)" = 0 ] || die "--fix-perms changes the runner's files: run it with sudo"
    dseditgroup -o read "$GROUP" >/dev/null 2>&1 || die "no group $GROUP: sudo $0 --daemon --user $RUSER first"
  fi
  if [ -z "$RUNNER_GIVEN" ] && [ -f "$DAEMON_PLIST" ]; then
    RUNNER="$(canon "$(plist_value "$DAEMON_PLIST" WorkingDirectory)")"
  fi
  [ -d "$RUNNER" ] || die "no runner checkout at $RUNNER (KAIBOT_RUNNER_CHECKOUT)"
  [ "$(ls -ld "$RUNNER" | awk '{print $3}')" = "$RUSER" ] || die "$RUNNER does not belong to $RUSER: nothing changed"
  within "$RUNNER" "$ENGINE" && die "$RUNNER is the engine's checkout: nothing changed"
  runner_perms
  rc=0; runner_helper_env || rc=$?  # #1966; 2 = the owner has no helper.env yet (said above), no failure
  [ "$rc" != 1 ] || exit 1
  exit 0
fi
if [ "$ACTION" = prepare ]; then prepare; say "prepared $RUNNER (engine checkout $ENGINE; nothing loaded)"; exit 0; fi

# install: stop the old job first (no tick starts while its state is copied), then set up, then load the new one
lock_free "$ENGINE/data/runner/runner.lock" || die "a runner tick is running in $ENGINE right now: try again once it" \
                                                   "ends (tail $ENGINE/data/runner/runner.log)"
was="$(plist_value "$PLIST" WorkingDirectory)"
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
prepare
[ -x "$RUNNER/.venv/bin/python" ] || die "No $RUNNER/.venv/bin/python (see above); the runner is not loaded"
"$RUNNER/.venv/bin/python" -c 'import yaml' 2>/dev/null || die "$RUNNER/.venv lacks pyyaml; the runner is not loaded"
write_plist
plutil -lint "$PLIST" >/dev/null
launchctl bootstrap "gui/$(id -u)" "$PLIST"
if [ -n "$was" ] && ! within "$was" "$RUNNER"; then say "moved $LABEL from $was to $RUNNER"; fi
say "installed $LABEL: every 15 minutes from $RUNNER (the engine's checkout $ENGINE is never pulled or run in)"
TOKEN_FILE="${KAIBOT_RUNNER_GH_TOKEN_FILE:-$HOME/Projects/kaibot-secrets/runner_gh_token}"
if bash "$HERE/scripts/runner_token.sh" --check >/dev/null 2>&1; then
  say "the runner's own GitHub token works: results are pushed and posted with it (#711)"
elif [ ! -e "$TOKEN_FILE" ] && [ ! -L "$TOKEN_FILE" ]; then
  say "WARNING owner login in use; install runner token: ./scripts/runner_token.sh --install (#711)"
else
  say "the runner token is refused: nothing is pushed or posted until it is fixed (./scripts/runner_token.sh --check)"
fi
"$RUNNER/.venv/bin/python" "$RUNNER/scripts/research_runner.py" --check --no-pull || say "queue.yaml has jobs that will be rejected (see above)"
