#!/usr/bin/env bash
# Start the Kaibot engine on this machine and keep it (and the Mac) awake while it runs.
#   ./scripts/run_engine.sh            run (Docker if it's running, otherwise Python 3.12+)
#   ./scripts/run_engine.sh --check    test keys and connections and the Mac's power settings, then exit. READ-ONLY
#                                      (#832): nothing is fetched, pulled, checked out, installed or built, and no
#                                      file of this checkout or of its .venv is written. Safe beside a running engine
#   ./scripts/run_engine.sh --prepare  make this checkout ready for a start, then exit: the pinned release (or main),
#                                      its packages (or the image). Starts nothing; refused while an engine runs
#   ./scripts/run_engine.sh --docker | --python   force one way
# Trades the release pinned with scripts/release.sh (data/RELEASE, or KAIBOT_RELEASE=<tag|main>). Nothing pinned (or
# `main`): #841, pinned is the default: with nothing pinned a start pins the newest verified release (release.sh
# --apply; refused when there is none); it pulls main only with KAIBOT_FOLLOW_MAIN=1, with WARNING lines at every
# start (audit 2 5.2, #682). One-command pin: ./scripts/release.sh --latest.
# Always-on (launchd, alarms, backups): scripts/install_service.sh, docs/ops/always_on.md.
# Stop with Ctrl-C. Nothing sells or stops the held shares until the engine is back: today's rule has no stop at Alpaca
# (docs/ops/failsafe.md).
# With the always-on service running it refuses (but --check): use ./scripts/service.sh restart (#613).
# The code in this folder changes only here, at a start or with --prepare: never `git pull` in it by hand (#832,
# docs/ops/always_on.md, "New code reaches the engine's folder only at a start").
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
MODE=auto; ARGS=(); PREPARE=0
for a in "$@"; do case "$a" in
  --docker) MODE=docker;; --python) MODE=python;; --prepare) PREPARE=1;; *) ARGS+=("$a");; esac; done
CHECK=0; for a in ${ARGS[@]+"${ARGS[@]}"}; do [ "$a" = --check ] && CHECK=1; done
if [ "$CHECK" = 1 ] && [ "$PREPARE" = 1 ]; then
  echo "--check (read-only) and --prepare (changes the checkout) do not go together: run them one after the other." >&2
  exit 2
fi
# #832 (audit 3, O-4): --check is read-only. Until then it pulled main into this checkout, rewrote the record of the
# running commit and ran pip install into the live .venv, under an engine that imports about 33 modules lazily. Here:
# git may not even refresh its index, and Python writes no .pyc file into src/ or .venv. No git call of the check may
# start git's automatic maintenance or gc either (#904 found one writing .git/objects): every git below, and in
# the scripts it calls, runs as with `-c maintenance.auto=false -c gc.auto=0`.
if [ "$CHECK" = 1 ]; then
  export GIT_OPTIONAL_LOCKS=0 PYTHONDONTWRITEBYTECODE=1
  export GIT_CONFIG_PARAMETERS="${GIT_CONFIG_PARAMETERS:+$GIT_CONFIG_PARAMETERS }'maintenance.auto'='false' 'gc.auto'='0'"
fi

# #613: while the always-on service runs (scripts/install_service.sh), it already runs the engine and the watchdog:
# refuse a second start by hand, before touching the checkout. The service's own run (scripts/service_run.sh) passes
# KAIBOT_SERVICE_RUN=<its pid>, the pid in data/live/service.pid. --check never starts an engine: always allowed.
service_pid() {  # the pid of a live service run (from its pid lock), else nothing
  local p; p="$(cat data/live/service.pid 2>/dev/null)"
  [ -n "$p" ] && kill -0 "$p" 2>/dev/null && grep -q service_run <<<"$(ps -p "$p" -o command= 2>/dev/null)" && echo "$p"
  return 0
}
service_job_running() {  # launchd (macOS) says the installed com.kaibot.engine job is running
  command -v launchctl >/dev/null 2>&1 &&
    grep -q 'state = running' <<<"$(launchctl print "gui/$(id -u)/com.kaibot.engine" 2>/dev/null)"
}
if [ "$CHECK" = 0 ]; then
  SVC_PID="$(service_pid)"
  if [ -z "${KAIBOT_SERVICE_RUN:-}" ] || [ "${KAIBOT_SERVICE_RUN}" != "$SVC_PID" ]; then
    if [ -n "$SVC_PID" ] || service_job_running; then
      echo "The always-on service is running${SVC_PID:+ (pid $SVC_PID)}: it already runs the engine and the watchdog." >&2
      echo "Not starting a second one. Use ./scripts/service.sh restart (or status, logs, stop)." >&2
      exit 1
    fi
  fi
fi
# Never two engines at once (one paper account would trade twice): refuse if one already runs on this machine.
# #832: asked here, before the checkout is touched. It was asked after the pull, so a start by hand that was refused
# (and now a --prepare) would still have put new code under the engine that runs. --check starts nothing: not asked.
if [ "$CHECK" = 0 ]; then ./scripts/engine_guard.sh || exit 1; fi

[ -f "$ENV_FILE" ] || { echo "No .env found at $ENV_FILE (set KAIBOT_ENV_FILE=/path/to/.env)"; exit 1; }
# #842 (audit 3 O-13): a secrets file that another user can read is refused, as the runner's token file is
# (research_runner.py: a regular file of this user, mode 600). Checked: the .env and the secrets files next to it
# (docs/ops/secrets.md). A file must belong to this user with no group or other bits; the folder must not be
# writable by group or others (a FAILED line) and should not be listable by them (a WARNING line).
stat_mode() { stat -L -c %a "$1" 2>/dev/null || stat -L -f %Lp "$1"; }  # GNU first: BSD stat -f means another thing
stat_uid() { stat -L -c %u "$1" 2>/dev/null || stat -L -f %u "$1"; }
secrets_modes() {  # one "FAILED: ..." or "WARNING: ..." line per problem; nothing when every file is private
  local dir f m u me; me="$(id -u)"; dir="$(dirname "$ENV_FILE")"
  for f in "$ENV_FILE" "$dir/helper.env" "$dir/data.env" "$dir/staging.env" "$dir/runner_gh_token" \
           "$dir/backup.pass"; do
    [ -e "$f" ] || continue
    m="$(stat_mode "$f")"; u="$(stat_uid "$f")"
    if [ "$u" != "$me" ]; then
      echo "FAILED: $f belongs to uid $u, not to you (uid $me): chown $(id -un) \"$f\" && chmod 600 \"$f\""
    elif (( 8#$m & 8#077 )); then
      echo "FAILED: $f has mode $m: others can read it. Fix: chmod 600 \"$f\""
    fi
  done
  m="$(stat_mode "$dir")"
  if (( 8#$m & 8#022 )); then
    echo "FAILED: the folder $dir has mode $m: others can replace its files. Fix: chmod 700 \"$dir\""
  elif (( 8#$m & 8#077 )); then
    echo "WARNING: the folder $dir has mode $m: others can list it. Fix: chmod 700 \"$dir\""
  fi
}
SECRETS_MODES="$(secrets_modes)"
if [ "$CHECK" = 0 ] && grep -q '^FAILED' <<<"$SECRETS_MODES"; then
  printf '%s\n' "$SECRETS_MODES" >&2
  echo "Refused: a secrets file others can read (docs/ops/secrets.md, 'File modes'). Fix the line(s) above." >&2
  exit 1
fi
[ "$CHECK" = 1 ] || [ -z "$SECRETS_MODES" ] || printf '%s\n' "$SECRETS_MODES" >&2
for k in ALPACA_API_KEY ALPACA_SECRET FRED_API_KEY; do
  grep -q "^$k=" "$ENV_FILE" || { echo "Missing $k in $ENV_FILE"; exit 1; }
done
grep -qE "^SUPABASE_SERVICE(_ROLE)?_KEY=" "$ENV_FILE" || {
  echo "Missing SUPABASE_SERVICE_KEY in $ENV_FILE (Supabase → Project Settings → API keys → Secret key, sb_secret_…)"; exit 1; }
# Pinned release (#121, docs/ops/always_on.md): with data/RELEASE or KAIBOT_RELEASE set, trade that tag (or main).
# Nothing pinned: release.sh --apply pins the newest verified release (#841, KAIBOT_FOLLOW_MAIN=0, the default), or
# refuses when there is none; only with KAIBOT_FOLLOW_MAIN=1 does it return no label, and the start pulls main (with
# the WARNING lines of #682).
CODE_NOTES=""
if [ "$CHECK" = 1 ]; then
  # #832: no release step, no pull, no record written. What is checked out, what the last start recorded and what is
  # pinned are compared from what is on disk (release.sh --status: read-only) and said; the check then runs the code
  # and the packages as they are.
  CODE_NOTES="$(bash scripts/release.sh --status 2>&1)" || true
  [ -z "$CODE_NOTES" ] || printf '%s\n' "$CODE_NOTES"
  CODE_SHA="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
else
  HEAD_BEFORE="$(git rev-parse HEAD 2>/dev/null || echo none)"
  RELEASE_LABEL="$(bash scripts/release.sh --apply)" || exit 1
  if [ -z "$RELEASE_LABEL" ]; then
    git pull --ff-only -q 2>/dev/null || echo "(could not pull the latest code; running what is here)"
  elif [ "$(git rev-parse HEAD)" != "$HEAD_BEFORE" ] && [ -z "${KAIBOT_REEXEC:-}" ]; then
    KAIBOT_REEXEC=1 exec bash scripts/run_engine.sh "$@"  # this script may have changed with the checkout
  fi
  CODE_SHA="${RELEASE_LABEL:-$(git rev-parse --short HEAD 2>/dev/null || echo unknown)}"  # recorded with every decision
  mkdir -p data/live
  [ -n "$RELEASE_LABEL" ] && echo "Release: $RELEASE_LABEL"
  if [ "$PREPARE" = 1 ]; then
    # nothing starts, so nothing is recorded as running. No engine runs here (the guards above): a record of an
    # earlier start that names another commit describes nothing any more, and --check would warn about it
    [ "$(cat data/live/running_commit 2>/dev/null)" = "$(git rev-parse HEAD 2>/dev/null)" ] ||
      rm -f data/live/running_commit
  else
    echo "$CODE_SHA $(date -u +%FT%TZ)" > data/live/running_release
    # #682: the full commit this start runs. service_run.sh removes it before each start; the ticker-check worker and
    # the price relay start only once it is here and equals the checkout's HEAD, so they run the engine's release,
    # not a tree that moved (or was not checked out yet).
    git rev-parse HEAD > data/live/running_commit 2>/dev/null || rm -f data/live/running_commit
  fi
fi
# QA-Ops audit (25 Nov 2026): one WARNING line when this checkout has uncommitted changes or is ahead of or behind
# origin/main as of the last fetch (informational only; the start goes on either way; it reads, never fetches)
bash scripts/checkout_drift.sh "$PWD" || true

awake() { if command -v caffeinate >/dev/null 2>&1; then caffeinate -is "$@"; else "$@"; fi; }
# --check (QA-Ops, the 24-25 Nov 2026 incident: the Mac mini slept 17 hours; audit 3 O-19, #853): the Mac's power
# settings (pmset -g custom). System sleep must be 0 (never) under EVERY power profile (AC, and battery or UPS where
# the Mac has one), and "restart after a power failure" (autorestart) on under AC power, else a FAILED line and --check
# exits 1. A Mac without per-profile sections: the current settings. Not a Mac: skipped.
mac_sleep() {
  echo "mac_sleep (pmset -g):"
  if ! command -v pmset >/dev/null 2>&1; then echo "  no pmset (not a Mac): skipped"; return 0; fi
  local all custom profiles bad="" ac v line name
  all="$(pmset -g 2>/dev/null || true)"
  printf '%s\n' "$all" | grep -E '^[[:space:]]*(sleep|disksleep|displaysleep|standby|powernap|autorestart)[[:space:]]' \
    | sed -e 's/^[[:space:]]*/  /' || true
  custom="$(pmset -g custom 2>/dev/null || true)"
  # one line per profile: "<profile>|<sleep>|<autorestart>" ("AC Power", "Battery Power", "UPS Power")
  profiles="$(printf '%s\n' "$custom" | awk '
    /^[^[:space:]].*Power:[[:space:]]*$/ { if (p != "") print p "|" s "|" r; p = $0; sub(/:[[:space:]]*$/, "", p); s = ""; r = ""; next }
    p != "" && $1 == "sleep" { s = $2 } p != "" && $1 == "autorestart" { r = $2 }
    END { if (p != "") print p "|" s "|" r }')"
  if [ -z "$profiles" ]; then  # no per-profile sections: the current settings stand for AC power
    profiles="AC Power|$(printf '%s\n' "$all" | awk '$1 == "sleep" {print $2; exit}')|$(printf '%s\n' "$all" | awk '$1 == "autorestart" {print $2; exit}')"
  fi
  while IFS='|' read -r name v ac; do
    [ -n "$name" ] || continue
    if [ "$v" = 0 ]; then echo "  system sleep on ${name}: 0 (never): ok"
    else echo "  FAILED: system sleep on ${name} is ${v:-unknown}, not 0: the Mac can fall asleep and stop the engine"; bad=1; fi
    if [ "$name" = "AC Power" ]; then
      if [ "$ac" = 1 ]; then echo "  restart after a power failure (autorestart): on: ok"
      else echo "  FAILED: restart after a power failure (autorestart) is ${ac:-unknown} on AC power, not 1"; bad=1; fi
    fi
  done <<<"$profiles"
  [ -z "$bad" ] && return 0
  echo "  (heartbeat, nightly bar refresh). Fix, every profile at once: sudo pmset -a sleep 0 disksleep 0 autorestart 1"
  echo "  (docs/ops/always_on.md)."
  return 1
}
# #853 (8 Dec 2026: a weekday 22:30 Berlin `pmset repeat` shutdown kept the Mac off at night, unseen by --check;
# docs/ops/incidents/2026-11-28-engine-silent.md, "Amendment, 8 Dec 2026"): pmset -g sched must list no repeating
# power event of any kind and no scheduled shutdown, sleep or restart, else a FAILED line and --check exits 1. A
# one-off wake or power-on (an app's alarm) is listed, never failed. Not a Mac: skipped.
mac_schedule() {
  echo "mac_schedule (pmset -g sched):"
  if ! command -v pmset >/dev/null 2>&1; then echo "  no pmset (not a Mac): skipped"; return 0; fi
  local sched found rep="" one="" kind line
  sched="$(pmset -g sched 2>/dev/null || true)"
  # one line per event: "R|<line>" (repeating), "B|<line>" (one-off shutdown, sleep or restart), "O|<line>" (other)
  found="$(printf '%s\n' "$sched" | awk '
    /^[^[:space:]]/ { sec = (tolower($0) ~ /^repeating/) ? "R" : "S"; next }
    NF == 0 || sec == "" { next }
    { l = $0; sub(/^[[:space:]]+/, "", l); t = l; sub(/^\[[0-9]+\][[:space:]]+/, "", t); split(t, w, /[[:space:]]+/)
      ty = tolower(w[1])
      if (sec == "R") print "R|" l
      else if (ty == "shutdown" || ty == "sleep" || ty == "restart") print "B|" l
      else print "O|" l }')"
  if [ -z "$found" ]; then echo "  no scheduled power events: ok"; return 0; fi
  while IFS='|' read -r kind line; do
    case "$kind" in
      R) echo "  FAILED: a repeating power event: ${line}"; rep=1 ;;
      B) echo "  FAILED: a scheduled shutdown, sleep or restart: ${line}"; one=1 ;;
      *) echo "  scheduled (one-off, not a shutdown, sleep or restart): ${line}" ;;
    esac
  done <<<"$found"
  [ -z "$rep$one" ] && return 0
  echo "  A scheduled shutdown or sleep stops the engine with a clean engine_stop and no planned stop, and nothing"
  echo "  starts it again until a login or the next weekday 13:00 (the 1-4 Dec and 7-8 Dec 2026 silences)."
  [ -n "$rep" ] && echo "  Fix: sudo pmset repeat cancel"
  [ -n "$one" ] && echo "  Fix: sudo pmset schedule cancelall"
  echo "  Then pmset -g sched lists nothing (docs/ops/always_on.md)."
  return 1
}
# #853 (audit 3 O-19): what decides whether the Mac comes back by itself after a restart. Reported, never failed:
# both are the owner's choice (docs/ops/always_on.md, "Restarts: updates and FileVault"). Not a Mac: skipped.
mac_restart() {
  echo "mac_restart (updates, FileVault, automatic login):"
  if ! command -v defaults >/dev/null 2>&1; then echo "  no defaults (not a Mac): skipped"; return 0; fi
  local upd fv user
  upd="$(defaults read /Library/Preferences/com.apple.SoftwareUpdate AutomaticallyInstallMacOSUpdates 2>/dev/null || true)"
  case "$upd" in
    0) echo "  macOS updates: download only (not installed by themselves): ok" ;;
    *) echo "  WARNING: macOS may install updates and restart by itself (AutomaticallyInstallMacOSUpdates ${upd:-not set})."
       echo "    Fix: System Settings > General > Software Update > Automatic updates: \"Install macOS updates\" off, or"
       echo "    sudo defaults write /Library/Preferences/com.apple.SoftwareUpdate AutomaticallyInstallMacOSUpdates -bool false" ;;
  esac
  fv="$(fdesetup status 2>/dev/null || true)"
  user="$(defaults read /Library/Preferences/com.apple.loginwindow autoLoginUser 2>/dev/null || true)"
  case "$fv" in
    *"FileVault is On"*)
      echo "  WARNING: FileVault is on: after a restart the Mac waits at the unlock screen and the engine starts only"
      echo "    when someone unlocks it (automatic login is not possible with FileVault). The choice is the owner's:"
      echo "    docs/ops/always_on.md, \"Restarts: updates and FileVault\"." ;;
    *"FileVault is Off"*)
      if [ -n "$user" ]; then echo "  FileVault off, automatic login as $user: the Mac comes back by itself: ok"
      else echo "  WARNING: FileVault is off but there is no automatic login: after a restart the engine waits for a login"
           echo "    (System Settings > Users & Groups > Automatically log in as)."; fi ;;
    *) echo "  FileVault: unknown (fdesetup gave no answer)" ;;
  esac
  return 0
}
finish() {  # the engine through caffeinate; with --check, then the Mac's sleep settings and the secrets' modes
  [ "$CHECK" = 1 ] || { awake "$@"; return; }
  local rc=0
  awake "$@" || rc=$?
  echo "secrets_files (#842: only you may read them):"
  if [ -z "$SECRETS_MODES" ]; then
    echo "  every secrets file is yours with mode 600 or stricter: ok"
  else
    printf '%s\n' "$SECRETS_MODES" | sed 's/^/  /'
    if grep -q '^FAILED' <<<"$SECRETS_MODES"; then
      echo "Fix the FAILED line above (a secrets file others can read): an engine start is refused until then."
      [ "$rc" != 0 ] || rc=1
    fi
  fi
  mac_restart
  if ! mac_schedule; then
    echo "Fix the FAILED line above (a scheduled power event on the Mac), then run --check again."
    [ "$rc" != 0 ] || rc=1
  fi
  if ! mac_sleep; then
    echo "Fix the FAILED line above (the Mac's sleep setting), then run --check again."
    [ "$rc" != 0 ] || rc=1
  fi
  # #832: a WARNING about the code on disk is said again last, where "ALL GOOD" is read (the exit code is the check's)
  if grep -q '^  WARNING:' <<<"$CODE_NOTES"; then
    echo "Read the WARNING under 'code on disk' above: this check ran the code on disk, not what a running engine loaded."
  fi
  exit "$rc"
}
prepared() {  # --prepare ends here: the code and its packages (or the image) are ready, nothing was started
  echo "Prepared $CODE_SHA ($1): nothing was started."
  echo "Check it with ./scripts/run_engine.sh --check; start it with ./scripts/service.sh start (or ./scripts/run_engine.sh)."
  exit 0
}
# The watchdog (separate process, own broker client) is left running when the engine stops or crashes:
# that is its job. It cancels entries if the engine goes quiet, keeps the stop of a multi-day rule that has one (today's has none) and sells the intraday
# shares at 15:55 (S80). One copy at a time.

if [ "$MODE" = docker ] || { [ "$MODE" = auto ] && command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; }; then
  if [ "$CHECK" = 1 ]; then
    # #832: the image as it is (the last start's build). Nothing is built: a build would replace the image the
    # ticker-check worker and the price relay are restarted from
    docker image inspect kaibot-engine >/dev/null 2>&1 || {
      echo "No kaibot-engine image here yet, and --check builds nothing (#832). Build it with"
      echo "./scripts/run_engine.sh --prepare --docker (no engine may be running), or start the engine once."
      echo "(Docker is running, so this check chose Docker; an engine in Python mode is checked with --check --python.)"
      exit 1; }
    echo "Checking with Docker (the kaibot-engine image as it is: nothing is built)…"
  else
    [ "$PREPARE" = 1 ] && echo "Preparing with Docker…" || echo "Starting with Docker…"
    docker build -q -t kaibot-engine --build-arg CODE_SHA="$CODE_SHA" \
      --build-arg BUILD_COMMIT="$(git rev-parse HEAD 2>/dev/null || echo unknown)" . >/dev/null
  fi
  [ "$PREPARE" = 0 ] || prepared "Docker: the kaibot-engine image is built"
  if [ "$CHECK" = 0 ]; then
    # Audit 6 O6-8 (#1556): a watchdog container left over from an earlier start ran the OLD image after a promotion
    # (it was started only when none ran) until Docker or the Mac restarted. As in Python mode, the old one is
    # stopped and today's image started, so the watchdog runs this start's code and settings.
    if grep -q . <<<"$(docker ps -aq -f name=^kaibot-watchdog$ 2>/dev/null)"; then
      docker rm -f kaibot-watchdog >/dev/null 2>&1 && echo "Stopped the watchdog container of the earlier start."
    fi
    docker run -d --rm --name kaibot-watchdog --label org.kaibot.code="$CODE_SHA" -e KAIBOT_ENV_FILE=/secrets/.env \
      -v "$ENV_FILE:/secrets/.env:ro" -v "$PWD/data/live:/data" kaibot-engine python -m kaibot.engine.watchdog \
      >/dev/null && echo "Watchdog started (container kaibot-watchdog, code $CODE_SHA)."
    # Audit 6 E36-5 (#1542): the container's log went only to `docker logs`, so the Healthchecks pinger, which reads
    # $LOG_DIR/watchdog.log (service_run.sh), never saw a watchdog trip, flatten or critical event in Docker mode.
    # A follower copies it into that file, as Python mode writes it; it follows a container the service's watchdog
    # keeper starts again, and ends when none runs for KAIBOT_WD_LOG_GRACE_S (default 600 s) or at the next start.
    LOG_DIR="${KAIBOT_LOG_DIR:-logs}"; mkdir -p "$LOG_DIR" data/live
    WD_LOGS_PID=data/live/watchdog_logs.pid
    if [ -f "$WD_LOGS_PID" ] && grep -q "kaibot-watchdog-log" <<<"$(ps -ww -p "$(cat "$WD_LOGS_PID")" -o command= 2>/dev/null)"; then
      kill "$(cat "$WD_LOGS_PID")" 2>/dev/null || true
    fi
    nohup bash -c '
      grace="${KAIBOT_WD_LOG_GRACE_S:-600}"; wait_s=15 last="" ret=""  # 15 s: the container just started
      wid() { docker ps -q -f name=^kaibot-watchdog$ 2>/dev/null | head -n 1; }
      child=""; trap '"'"'[ -n "$child" ] && kill "$child" 2>/dev/null; exit 0'"'"' TERM INT HUP
      while :; do
        waited=0
        until [ -n "$(wid)" ]; do [ "$waited" -ge "$wait_s" ] && exit 0; sleep 5; waited=$((waited + 5)); done
        id="$(wid)"; wait_s="$grace"
        if [ "$id" = "$last" ]; then docker logs -f --since "$ret" "$id" 2>&1 &  # the same container: no repeats
        else docker logs -f "$id" 2>&1 & fi  # a new container (--rm): its whole log
        child=$!; wait "$child"; child=""
        last="$id"; ret="$(date -u +%Y-%m-%dT%H:%M:%SZ)"; sleep 1
      done' kaibot-watchdog-log </dev/null >> "$LOG_DIR/watchdog.log" 2>/dev/null &
    echo $! > "$WD_LOGS_PID"; echo "Watchdog log: $LOG_DIR/watchdog.log (followed from the container)."
  fi
  # #206: the live daily path reads the daily store (written on this Mac by ./scripts/fetch_daily.sh). The image has
  # no data/ folder, so the store is mounted read-only (KAIBOT_DAILY_DATA from the environment or the .env, else
  # ./data: the folder that holds daily/). Without it the daily path finds no store and decides nothing.
  DAILY_HOST="${KAIBOT_DAILY_DATA:-$(sed -n 's/^KAIBOT_DAILY_DATA=//p' "$ENV_FILE" | tail -1 | tr -d "\"'")}"
  DAILY_HOST="${DAILY_HOST:-$PWD/data}"
  DAILY_MOUNT=()
  [ -d "$DAILY_HOST/daily" ] && DAILY_MOUNT=(-v "$DAILY_HOST/daily:/kaibot-daily/daily:ro" -e KAIBOT_DAILY_DATA=/kaibot-daily)
  # #832: --check on a checkout that has no data/live yet mounts none (Docker would create the folder)
  LIVE_MOUNT=(-v "$PWD/data/live:/data"); [ "$CHECK" = 0 ] || [ -d data/live ] || LIVE_MOUNT=()
  # #841 (audit 3 O-22): the promotion record, read-only and outside /data (engine_entry.sh reads /promotion/promoted)
  [ -d data/promotion ] && LIVE_MOUNT+=(-v "$PWD/data/promotion:/promotion:ro")
  finish docker run --rm --name kaibot-engine -e KAIBOT_ENV_FILE=/secrets/.env ${DAILY_MOUNT[@]+"${DAILY_MOUNT[@]}"} \
    -v "$ENV_FILE:/secrets/.env:ro" ${LIVE_MOUNT[@]+"${LIVE_MOUNT[@]}"} kaibot-engine sh /app/scripts/engine_entry.sh \
    ${ARGS[@]+"${ARGS[@]}"}  # #727: the image's entry (the promotion check, then python -m kaibot.engine)
else
  if [ "$CHECK" = 1 ]; then
    # #832: the environment as it is (the last start's install). Nothing is created or installed: pip install into
    # the live .venv changed the packages under the running engine
    [ -x .venv/bin/python ] || {
      echo "No Python environment here yet (.venv), and --check installs nothing (#832). Build it with"
      echo "./scripts/run_engine.sh --prepare (no engine may be running), or start the engine once."
      exit 1; }
    echo "Checking with $(.venv/bin/python --version 2>&1) (.venv as it is: nothing is installed)…"
  else
    PY="$(command -v python3.13 || command -v python3.12 || command -v python3 || true)"
    if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
      echo "Needs Python 3.12+ or Docker Desktop. Install one:  brew install python@3.13   (or Docker Desktop)"; exit 1
    fi
    [ "$PREPARE" = 1 ] && echo "Preparing with $("$PY" --version)…" || echo "Starting with $("$PY" --version)…"
    [ -d .venv ] || "$PY" -m venv .venv
    .venv/bin/pip install -q --disable-pip-version-check --require-hashes -r requirements-engine.txt  # locked (uv.lock export, #122)
  fi
  [ "$PREPARE" = 0 ] || prepared "Python: .venv holds the packages of requirements-engine.txt"
  # python.org's macOS Python has no root certificates until "Install Certificates.command" is run: use certifi's.
  export SSL_CERT_FILE="${SSL_CERT_FILE:-$(.venv/bin/python -m certifi)}"
  WD_PID=data/live/watchdog.pid
  # Restart a watchdog left over from an earlier start, so it runs today's code and settings.
  if [ "$CHECK" = 0 ] && [ -f "$WD_PID" ] && grep -q kaibot.engine.watchdog <<<"$(ps -p "$(cat "$WD_PID")" -o command= 2>/dev/null)"; then
    OLD_WD="$(cat "$WD_PID")"; kill "$OLD_WD" 2>/dev/null || true
    for _ in $(seq 30); do kill -0 "$OLD_WD" 2>/dev/null || break; sleep 1; done  # #613: let it release its lock
  fi
  if [ "$CHECK" = 0 ]; then
    LOG_DIR="${KAIBOT_LOG_DIR:-logs}"; mkdir -p "$LOG_DIR"  # the service sets ~/Library/Logs/kaibot
    KAIBOT_ENV_FILE="$ENV_FILE" KAIBOT_DATA_DIR="$PWD/data/live" PYTHONPATH="$PWD/src" \
      nohup .venv/bin/python -m kaibot.engine.watchdog \
      >> "$LOG_DIR/watchdog.log" 2>&1 &
    echo $! > "$WD_PID"; echo "Watchdog started (pid $(cat "$WD_PID"), log: $LOG_DIR/watchdog.log)."
  fi
  KAIBOT_ENV_FILE="$ENV_FILE" KAIBOT_DATA_DIR="$PWD/data/live" PYTHONPATH="$PWD/src" \
    KAIBOT_CODE_SHA="$CODE_SHA" \
    finish .venv/bin/python -m kaibot.engine ${ARGS[@]+"${ARGS[@]}"}
fi
