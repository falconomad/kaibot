#!/usr/bin/env bash
# What the launchd agents run (issue #121). Not for hand use: start by hand with ./scripts/run_engine.sh.
#   service_run.sh engine   one engine run through run_engine.sh, with the alarm pinger and the ticker-check worker
#                           (scripts/run_ticker_checks.py, read-only, log ticker_checks.log) beside it, and the price
#                           relay (scripts/price_stream.py) when KAIBOT_PRICE_STREAM=on
#   service_run.sh daily    nightly job: rotate logs, back up local files, refresh the daily bar store (a second run
#                           the same day only refreshes the store), the Alpha Vantage batch once a day (#891,
#                           KAIBOT_AV_EARNINGS); on Saturdays also the migration record check (#888); after the
#                           refresh, the custom lists' history requests (#1015, KAIBOT_CUSTOM_HISTORY=0 skips them);
#                           last, installs or updates the new-listing watch's agent when it is missing or differs
#                           (#376: install_service.sh --only collect-alt; macOS only, never fails the daily job)
#   service_run.sh collect-alt   the new-listing watch (#376): scripts/collect_alt.py --source listings once per
#                           day (log logs/collect_alt.log), a Healthchecks /log ping either way (a shadow collector:
#                           never the /fail alarm); KAIBOT_COLLECT_ALT=0 skips it
# Settings (written into the plist by install_service.sh): KAIBOT_SERVICE_MODE (docker|python), KAIBOT_ENV_FILE,
# KAIBOT_LOG_DIR. KAIBOT_PRICE_STREAM=on adds the price relay (scripts/price_stream.py, log price_stream.log; off by
# default; read like the others, on/off or 1/0). KAIBOT_TICKER_CHECKS=0 turns the worker off and KAIBOT_DAILY_FETCH=0 skips the nightly bar refresh,
# each read from the service's environment or the .env (`switch`: an explicit 0 or 1). Exit codes for launchd
# (KeepAlive restarts only after a non-zero exit; the worker never changes them):
#   0  clean stop (service.sh stop, logout) or on hold (data/HOLD): launchd leaves it stopped. An engine that exits
#      cleanly with no stop request outside a session too (09:30-16:00 New York time, weekdays)
#   1  an engine that exits cleanly with no stop request INSIDE a session (audit 3 O-18, #852): the 24 Nov
#      outage began so, and launchd restarts only after a non-zero exit. Its alarm says so. The session clock is
#      `TZ=America/New_York date`; KAIBOT_SESSION_NOW="<ISO weekday> <HHMM>" sets it (tests)
#   1  failed, refused or waiting for something (Docker, another engine): launchd tries again after 60 s
#      (an engine that refused its journal, its exit code 4, is tried again too and says so each time: the alarm
#      names the journal; it starts by itself once the journal is fixed)
#      An engine that refused to start because its run holds multi-day sleeves and it has no daily path (its exit
#      code 5: KAIBOT_MULTIDAY off, or no multi-day rule enabled) waits KAIBOT_REFUSED_BACKOFF_S (300 s) first, then
#      exits 1: one line and one alarm per try, about every 6 minutes, not every minute. A restart cannot cure it;
#      it starts by itself once the .env (or config/profiles.yaml) is fixed. A stop during the wait exits 0.
set -uo pipefail
cd "$(dirname "$0")/.."
REPO="$PWD"
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
LOG_DIR="${KAIBOT_LOG_DIR:-$HOME/Library/Logs/kaibot}"
MODE="${KAIBOT_SERVICE_MODE:-auto}"
KEEP_LOGS="${KAIBOT_LOG_KEEP:-14}"
export KAIBOT_ENV_FILE="$ENV_FILE" KAIBOT_LOG_DIR="$LOG_DIR"
mkdir -p "$LOG_DIR" data/live
say() { echo "$(date '+%Y-%m-%d %H:%M:%S') service $*"; }

# A setting as the engine reads its settings (engine/config.py): the service's own environment when the variable is
# set there, else the .env file (install_service.sh writes only KAIBOT_ENV_FILE, KAIBOT_LOG_DIR and
# KAIBOT_SERVICE_MODE into the plist), else the default. Same parsing: KEY=VALUE, " #" starts a comment, quotes off.
setting() {  # setting NAME DEFAULT
  local name="$1" def="$2" line v
  if [ -n "${!name+x}" ]; then
    v="${!name}"
  else
    line="$(grep -E "^[[:space:]]*(export[[:space:]]+)?$name=" "$ENV_FILE" 2>/dev/null | tail -n 1)"
    [ -n "$line" ] || { echo "$def"; return 0; }
    v="${line#*=}"
    v="${v%% \#*}"
    v="$(printf '%s' "$v" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    v="${v#\"}"; v="${v%\"}"; v="${v#\'}"; v="${v%\'}"
  fi
  [ -n "$v" ] || v="$def"
  echo "$v"
}
switch() {  # switch NAME DEFAULT: true for an explicit 1; any value but 0 or 1 keeps the default and says so
  local v; v="$(setting "$1" "$2")"
  case "$v" in
    0|1) ;;
    *) say "$1='$v' is not 0 or 1: the default ($2) is used"; v="$2" ;;
  esac
  [ "$v" = 1 ]
}

# Say a waiting reason once, not every 60 s: the marker remembers the last one.
NOTE=data/live/service.note
note_once() { [ "$(cat "$NOTE" 2>/dev/null)" = "$1" ] || { say "$1"; echo "$1" > "$NOTE"; }; }

python_for_alarms() {
  local p
  for p in "$REPO/.venv/bin/python" "$(command -v python3 || true)"; do
    [ -n "$p" ] && [ -x "$p" ] && { echo "$p"; return 0; }
  done
  return 1
}
hc() {  # hc start|success|fail|log [message]: never blocks the caller for long, never fails it
  local py; py="$(python_for_alarms)" || return 0
  "$py" scripts/healthcheck.py --env-file "$ENV_FILE" "$@" 2>>"$LOG_DIR/healthcheck.log" || true
}

# Audit 8 O8-4 (#2042): what the dashboard's Safety page is told about this Mac, through the engine's heartbeat
# (src/kaibot/engine/mac_report.py). Two files in data/live: whether each alarm has a ping address (true or false,
# never the address), and how the last nightly job ended. Never fails the caller.
mac_file() {  # mac_file NAME JSON: written whole or not at all
  { printf '%s\n' "$2" > "data/live/$1.tmp" && mv -f "data/live/$1.tmp" "data/live/$1"; } 2>/dev/null || true
}
mac_alarms() {  # a job without a check of its own uses the engine's (healthcheck.py, check_url)
  local e=false d=false r=false
  python_for_alarms >/dev/null && {
    [ -z "$(setting HEALTHCHECKS_PING_URL "")" ] || { e=true; d=true; r=true; }
    [ -z "$(setting HEALTHCHECKS_DAILY_URL "")" ] || d=true
    [ -z "$(setting HEALTHCHECKS_RELEASE_URL "")" ] || r=true
  }
  mac_file mac_alarms.json "{\"at\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\", \"engine\": $e, \"daily\": $d, \"release\": $r}"
}
json_words() {  # json_words WORD...: ["a", "b"]; only plain words, so nothing needs quoting
  local w out=""
  for w in "$@"; do case "$w" in ''|*[!a-z0-9_]*) ;; *) out="$out${out:+, }\"$w\"" ;; esac; done
  printf '[%s]' "$out"
}

rotate() {  # copy-truncate (launchd keeps its log files open in append mode); keep $KEEP_LOGS gzipped copies
  local f="$1" max="${2:-0}" size i
  [ -s "$f" ] || return 0
  size="$(wc -c <"$f" | tr -d ' ')"
  [ "$size" -ge "$max" ] || return 0
  for ((i = KEEP_LOGS - 1; i >= 1; i--)); do [ -f "$f.$i.gz" ] && mv -f "$f.$i.gz" "$f.$((i + 1)).gz"; done
  rm -f "$f.$((KEEP_LOGS + 1)).gz"
  cp "$f" "$f.1" && : >"$f" && gzip -f "$f.1"
}

# ---- #682 (audit 2 5.2): the ticker-check worker and the price relay run the engine's release. They run from this
# checkout's tree, so each (re)start waits until run_engine.sh has checked out the pinned release (or pulled main)
# and written the commit it runs to data/live/running_commit (removed before every engine start, below), and starts
# only while the checkout's HEAD is still that commit. A tree that moved under a running engine (a hand checkout or
# pull) does not start them on code the engine does not run: they wait, said once in their log, until the next
# engine start.
ENGINE_COMMIT=data/live/running_commit
code_problem() {  # "" when the checkout's HEAD is the commit this engine run started on; else why not
  local want have
  want="$(cat "$ENGINE_COMMIT" 2>/dev/null)"
  have="$(git -C "$REPO" rev-parse HEAD 2>/dev/null)"
  if [ -z "$want" ]; then echo "waiting for the engine's release checkout (no $ENGINE_COMMIT yet)"
  elif [ -z "$have" ]; then echo "cannot read the checkout's commit (git rev-parse HEAD failed)"
  elif [ "$want" != "$have" ]; then
    echo "the checkout is at ${have:0:7}, not at the engine's ${want:0:7}: not starting on code the engine does not run"
  fi
  return 0
}
code_at() { git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo unknown; }

# ---- the ticker-check worker (M5 S68, #96): answers the dashboard's ticker checks (My lists) within seconds while
# the engine service is up, market hours or not. A separate, read-only process (asset record, daily bars, Finnhub
# industry under the config/sources.yaml budgets; it never trades). Restarted when it dies (5 s, doubling to 5 min);
# stopped with the engine. It never blocks the engine or changes the service's exit code.
CHECKS_PID=data/live/ticker_checks.pid
CHECKS_LOG="$LOG_DIR/ticker_checks.log"
CHECKS_NOTE=data/live/ticker_checks.note
CHECKS_BOX=kaibot-ticker-checks
W_PID=""; W_KIND=""; W_CMD=()

# #712 (audit 2 7.2, docs/ops/secrets.md): the worker and the relay need market data only, so with data.env their
# Alpaca key is the data pair of a second, empty paper account, never the trading pair. Without data.env (Product,
# 26 Nov 2026: nothing stops before the owner's setup) they run as before #712 and say so with a WARNING in their logs.
# A file is mounted into a Docker box only when it exists (a missing one would become an empty folder).
HELPER_ENV="${KAIBOT_HELPER_ENV_FILE:-$HOME/Projects/kaibot-secrets/helper.env}"
DATA_ENV="${KAIBOT_DATA_ENV_FILE:-$HOME/Projects/kaibot-secrets/data.env}"

checks_cmd() {  # W_CMD and W_KIND for this machine; 1 when it cannot run yet (no .venv with the deps, no image)
  local py="$REPO/.venv/bin/python" cert
  if [ -x "$py" ] && PYTHONPATH="$REPO/src" "$py" -c \
      'import kaibot.common.http, kaibot.engine.alpaca, kaibot.engine.store, kaibot.engine.tickercheck' 2>/dev/null; then
    # python.org's macOS Python has no root certificates: certifi's, as run_engine.sh does
    cert="${SSL_CERT_FILE:-$("$py" -m certifi 2>/dev/null)}"
    W_KIND=venv; W_CMD=(env PYTHONUNBUFFERED=1 ${cert:+SSL_CERT_FILE="$cert"}
                        "$py" -u scripts/run_ticker_checks.py --env "$ENV_FILE" --data-env "$DATA_ENV")
  elif [ "$MODE" = docker ] && docker image inspect kaibot-engine >/dev/null 2>&1; then
    # no .venv on a Docker Mac: the engine's image (built by run_engine.sh), with today's worker script mounted.
    # The .env is mounted for its Supabase key only: the worker skips the trading pair's lines (#712)
    local data=()
    [ -f "$DATA_ENV" ] && data=(-v "$DATA_ENV:/secrets/data.env:ro")
    # anything else at that path (a dangling link, a folder): the worker must stop, not fall back; an empty
    # /secrets/data.env folder inside the box does that (the worker refuses a data path that is not a file)
    { [ -e "$DATA_ENV" ] || [ -L "$DATA_ENV" ]; } && [ ! -f "$DATA_ENV" ] && data=(--tmpfs /secrets/data.env)
    W_KIND=docker; W_CMD=(docker run --rm --init --name "$CHECKS_BOX" -e KAIBOT_ENV_FILE=/secrets/.env
      -v "$ENV_FILE:/secrets/.env:ro" ${data[@]+"${data[@]}"}
      -v "$REPO/scripts/run_ticker_checks.py:/app/scripts/run_ticker_checks.py:ro"
      -v "$REPO/src/kaibot/common/secret_files.py:/app/src/kaibot/common/secret_files.py:ro"
      kaibot-engine python -u scripts/run_ticker_checks.py --env /secrets/.env --data-env /secrets/data.env)
  else
    return 1
  fi
}

checks_stop_worker() {
  if [ -n "$W_PID" ]; then
    kill -TERM "$W_PID" 2>/dev/null
    for _ in $(seq 10); do kill -0 "$W_PID" 2>/dev/null || break; sleep 1; done
    kill -KILL "$W_PID" 2>/dev/null
    wait "$W_PID" 2>/dev/null
  fi
  [ "$W_KIND" = docker ] && docker rm -f "$CHECKS_BOX" >/dev/null 2>&1
  W_PID=""; rm -f "$CHECKS_PID"
}

checks_loop() {  # checks_loop ENGINE_PID WRAPPER_PID: in the background, output to the worker's log only
  local engine="$1" parent="$2" delay=5 started code why
  alive() { kill -0 "$engine" 2>/dev/null && kill -0 "$parent" 2>/dev/null; }
  nap() { local i; for ((i = 0; i < $1; i++)); do alive || return 1; sleep 1; done; }
  trap 'checks_stop_worker; say "ticker-check worker stopped with the engine"; exit 0' TERM INT HUP
  nap "${KAIBOT_CHECKS_START_DELAY:-10}" || exit 0  # let run_engine.sh check out the release and build first
  while alive; do
    why="$(code_problem)"
    if [ -n "$why" ]; then  # #682: only the engine's release
      [ "$(cat "$CHECKS_NOTE" 2>/dev/null)" = "$why" ] || { say "ticker-check worker: $why"; echo "$why" > "$CHECKS_NOTE"; }
      nap 1 || break; continue
    fi
    if ! checks_cmd; then
      local why="cannot start the ticker-check worker yet: no .venv with the engine's packages"
      [ "$MODE" = docker ] && why="$why and no kaibot-engine image"
      [ "$(cat "$CHECKS_NOTE" 2>/dev/null)" = "$why" ] || { say "$why (retrying every minute)"; echo "$why" > "$CHECKS_NOTE"; }
      nap 60 || break; continue
    fi
    rm -f "$CHECKS_NOTE"; started=$SECONDS
    "${W_CMD[@]}" </dev/null &
    W_PID=$!; echo "$W_PID" > "$CHECKS_PID"
    say "ticker-check worker started (pid $W_PID, $W_KIND, code $(code_at))"
    while alive && kill -0 "$W_PID" 2>/dev/null; do sleep 1; done
    alive || break
    wait "$W_PID"; code=$?; W_PID=""; rm -f "$CHECKS_PID"
    [ $((SECONDS - started)) -ge 300 ] && delay=5
    say "ticker-check worker exited with code $code: starting it again in $delay s"
    nap "$delay" || break
    delay=$((delay * 2 > 300 ? 300 : delay * 2))
  done
  checks_stop_worker; say "ticker-check worker stopped with the engine"
}

checks_reap() {  # a worker left by a killed service run: stop it, so two workers never answer the same rows
  local p; p="$(cat "$CHECKS_PID" 2>/dev/null)"
  if [ -n "$p" ] && grep -q run_ticker_checks <<<"$(ps -p "$p" -o command= 2>/dev/null)"; then
    kill "$p" 2>/dev/null; say "stopped a ticker-check worker left from an earlier run (pid $p)"
  fi
  rm -f "$CHECKS_PID"
  [ "$MODE" = docker ] && docker rm -f "$CHECKS_BOX" >/dev/null 2>&1
  return 0
}

checks_end() {  # $1 = the loop's pid: give it 15 s to stop the worker, then end its process group
  # 30 Dec 2026: the group's KILL always comes, also when the loop ended by itself in time: a stop that reached it
  # between the helper's start and its `$!` left the helper running, with no pid file to find it by.
  kill -TERM "$1" 2>/dev/null
  for _ in $(seq 15); do kill -0 "$1" 2>/dev/null || break; sleep 1; done
  kill -KILL -- "-$1" 2>/dev/null; kill -KILL "$1" 2>/dev/null
  [ "$MODE" = docker ] && docker rm -f "$CHECKS_BOX" >/dev/null 2>&1
  rm -f "$CHECKS_PID"; return 0
}

# ---- the price relay (20 Nov 2026): scripts/price_stream.py streams the held stocks' IEX prices to the dashboard
# (Supabase Realtime, at most one message a second, market hours only). Off unless KAIBOT_PRICE_STREAM=on. A separate
# process in its own process group: it sends no order and writes no trading table. Whatever it does (fails, hangs,
# exits) never reaches the engine: nothing here signals, waits on or restarts the engine, and the service's exit
# code is the engine's alone. Restarted when it dies (5 s, doubling to 5 min); stopped with the engine.
STREAM_PID=data/live/price_stream.pid
STREAM_LOG="$LOG_DIR/price_stream.log"
STREAM_NOTE=data/live/price_stream.note
STREAM_BOX=kaibot-price-stream
S_PID=""; S_KIND=""; S_CMD=()

stream_on() {  # KAIBOT_PRICE_STREAM: on/1 starts the relay; off/0/unset does not; anything else is off, said once
  local v; v="$(setting KAIBOT_PRICE_STREAM off | tr '[:upper:]' '[:lower:]')"
  case "$v" in
    on|1|true|yes) return 0 ;;
    off|0|false|no) return 1 ;;
    *) say "KAIBOT_PRICE_STREAM='$v' is not on or off: the price relay stays off"; return 1 ;;
  esac
}

stream_cmd() {  # S_CMD and S_KIND; 1 when it cannot run yet. Needs Python 3.11+ only (no package beyond the stdlib).
  local py cert
  for py in "$REPO/.venv/bin/python" "$(command -v python3 || true)"; do
    if [ -n "$py" ] && [ -x "$py" ] && PYTHONPATH="$REPO/src" "$py" -c \
        'import sys; assert sys.version_info >= (3, 11); import kaibot.engine.config' 2>/dev/null; then
      cert="${SSL_CERT_FILE:-$("$py" -m certifi 2>/dev/null)}"
      S_KIND=python; S_CMD=(env PYTHONUNBUFFERED=1 ${cert:+SSL_CERT_FILE="$cert"}
                            "$py" -u scripts/price_stream.py --env "$ENV_FILE" --helper-env "$HELPER_ENV"
                            --data-env "$DATA_ENV")
      return 0
    fi
  done
  if [ "$MODE" = docker ] && docker image inspect kaibot-engine >/dev/null 2>&1; then
    # M10 1.26 (#451), #712: the relay's helper modules come from the repo like the script (an older image lacks
    # them). With data.env the box gets ONLY the helpers' file and the data file: never the engine's .env (the
    # service key and the trading key stay out). Without it, as before #712: the helpers' file, else the .env
    local secrets=(-v "$ENV_FILE:/secrets/.env:ro")
    [ -f "$HELPER_ENV" ] && secrets=(-v "$HELPER_ENV:/secrets/helper.env:ro")
    if [ -e "$DATA_ENV" ] || [ -L "$DATA_ENV" ]; then  # never the .env once data.env exists, whatever is missing
      secrets=(--tmpfs /secrets/data.env)  # not a regular file: the relay refuses it, no fall-back
      [ -f "$DATA_ENV" ] && secrets=(-v "$DATA_ENV:/secrets/data.env:ro")
      [ -f "$HELPER_ENV" ] && secrets+=(-v "$HELPER_ENV:/secrets/helper.env:ro")
    fi
    S_KIND=docker; S_CMD=(docker run --rm --init --name "$STREAM_BOX" "${secrets[@]}"
      -v "$REPO/scripts/price_stream.py:/app/scripts/price_stream.py:ro"
      -v "$REPO/src/kaibot/common/helper_session.py:/app/src/kaibot/common/helper_session.py:ro"
      -v "$REPO/src/kaibot/common/secret_files.py:/app/src/kaibot/common/secret_files.py:ro"
      kaibot-engine python -u scripts/price_stream.py --env /secrets/.env --helper-env /secrets/helper.env
      --data-env /secrets/data.env)
    return 0
  fi
  return 1
}

stream_stop_relay() {
  if [ -n "$S_PID" ]; then
    kill -TERM "$S_PID" 2>/dev/null
    for _ in $(seq 10); do kill -0 "$S_PID" 2>/dev/null || break; sleep 1; done
    kill -KILL "$S_PID" 2>/dev/null
    wait "$S_PID" 2>/dev/null
  fi
  [ "$S_KIND" = docker ] && docker rm -f "$STREAM_BOX" >/dev/null 2>&1
  S_PID=""; rm -f "$STREAM_PID"
}

stream_loop() {  # stream_loop ENGINE_PID WRAPPER_PID: in the background, output to the relay's log only
  local engine="$1" parent="$2" delay=5 started code why
  alive() { kill -0 "$engine" 2>/dev/null && kill -0 "$parent" 2>/dev/null; }
  nap() { local i; for ((i = 0; i < $1; i++)); do alive || return 1; sleep 1; done; }
  trap 'stream_stop_relay; say "price relay stopped with the engine"; exit 0' TERM INT HUP
  nap "${KAIBOT_STREAM_START_DELAY:-15}" || exit 0  # after run_engine.sh has checked out the release
  while alive; do
    why="$(code_problem)"
    if [ -n "$why" ]; then  # #682: only the engine's release
      [ "$(cat "$STREAM_NOTE" 2>/dev/null)" = "$why" ] || { say "price relay: $why"; echo "$why" > "$STREAM_NOTE"; }
      nap 1 || break; continue
    fi
    if ! stream_cmd; then
      local why="cannot start the price relay yet: no Python 3.11+ with the repo's src"
      [ "$MODE" = docker ] && why="$why and no kaibot-engine image"
      [ "$(cat "$STREAM_NOTE" 2>/dev/null)" = "$why" ] || { say "$why (retrying every minute)"; echo "$why" > "$STREAM_NOTE"; }
      nap 60 || break; continue
    fi
    rm -f "$STREAM_NOTE"; started=$SECONDS
    "${S_CMD[@]}" </dev/null &
    S_PID=$!; echo "$S_PID" > "$STREAM_PID"
    say "price relay started (pid $S_PID, $S_KIND, code $(code_at))"
    while alive && kill -0 "$S_PID" 2>/dev/null; do sleep 1; done
    alive || break
    wait "$S_PID"; code=$?; S_PID=""; rm -f "$STREAM_PID"
    [ $((SECONDS - started)) -ge 300 ] && delay=5
    say "price relay exited with code $code: starting it again in $delay s (the engine is not affected)"
    nap "$delay" || break
    delay=$((delay * 2 > 300 ? 300 : delay * 2))
  done
  stream_stop_relay; say "price relay stopped with the engine"
}

stream_reap() {  # a relay left by a killed service run: stop it, so two never hold the one IEX connection
  local p; p="$(cat "$STREAM_PID" 2>/dev/null)"
  if [ -n "$p" ] && grep -q price_stream <<<"$(ps -p "$p" -o command= 2>/dev/null)"; then
    kill "$p" 2>/dev/null; say "stopped a price relay left from an earlier run (pid $p)"
  fi
  rm -f "$STREAM_PID"
  [ "$MODE" = docker ] && docker rm -f "$STREAM_BOX" >/dev/null 2>&1
  return 0
}

stream_end() {  # $1 = the loop's pid: give it 15 s to stop the relay, then end its process group
  # the group's KILL always comes: see checks_end
  kill -TERM "$1" 2>/dev/null
  for _ in $(seq 15); do kill -0 "$1" 2>/dev/null || break; sleep 1; done
  kill -KILL -- "-$1" 2>/dev/null; kill -KILL "$1" 2>/dev/null
  [ "$MODE" = docker ] && docker rm -f "$STREAM_BOX" >/dev/null 2>&1
  rm -f "$STREAM_PID"; return 0
}

# ---- keep the Mac awake while the engine runs (QA-Ops, the 24-25 Nov 2026 incident: the Mac mini fell asleep at
# 23:45 Berlin, the engine's heartbeat stopped for about 17 hours and the nightly bar refresh did not run). One power
# assertion pair for the whole engine run, held by `caffeinate -i -s -w <pid of run_engine.sh>`: it ends by itself
# when that process ends (a crash, a stop, the service killed), and keep_awake_end ends it once the engine has exited.
# -s ("PreventSystemSleep") is the one that matters on a Mac mini: it holds back system sleep itself, and macOS
# honours it only on AC power, which a Mac mini always is. -i ("PreventUserIdleSystemSleep") only holds back the idle
# timer, but it holds on any power source: it covers the case -s does not (a UPS that tells macOS it is on battery).
# run_engine.sh's own `caffeinate -is` around the engine stays (a start by hand); this one also covers the
# release checkout, the pip install or the image build before it, in its own process group. Not a Mac (no
# caffeinate): said once per run, nothing else changes.
KEEP_AWAKE_PID=""
# ---- the watchdog keeper (v1 platforms audit G2, #1147). run_engine.sh starts the watchdog once per engine start and
# leaves it running; nothing restarted one that died. While the engine runs, this loop looks once a minute
# (KAIBOT_WD_KEEP_S) after a first wait (KAIBOT_WD_KEEP_START_DELAY, 120 s, so run_engine.sh's own stop-and-start of
# the watchdog is over): when no live kaibot watchdog holds data/live/watchdog.lock and the pid in
# data/live/watchdog.pid is gone, it starts one the way run_engine.sh does. It never starts, stops or signals an
# engine; the watchdog's own lock (#613) still refuses a second watchdog. Python mode only (Docker: the container
# kaibot-watchdog, started by run_engine.sh --docker, is started again the same way). Stopped with the engine; the
# watchdog it started is left running, as run_engine.sh leaves its own (a TERM to the loop alone, not its group).
WD_PIDFILE=data/live/watchdog.pid
WD_LOCK=data/live/watchdog.lock

wd_is_watchdog() { [ -n "${1:-}" ] && grep -q kaibot.engine.watchdog <<<"$(ps -p "$1" -o command= 2>/dev/null)"; }

wd_running() {  # 0 when a live kaibot watchdog of this machine is known (lock or pid file); the lock's pid wins
  local held
  held="$(sed -n 's/.*"pid": *\([0-9][0-9]*\).*/\1/p' "$WD_LOCK" 2>/dev/null | head -1)"
  if wd_is_watchdog "$held"; then
    [ "$(cat "$WD_PIDFILE" 2>/dev/null)" = "$held" ] || echo "$held" > "$WD_PIDFILE"
    return 0
  fi
  wd_is_watchdog "$(cat "$WD_PIDFILE" 2>/dev/null)"
}

wd_start() {  # as run_engine.sh starts it (Python mode)
  local py="$REPO/.venv/bin/python" cert
  [ -x "$py" ] || { say "watchdog keeper: no .venv: cannot start the watchdog"; return 1; }
  cert="${SSL_CERT_FILE:-$("$py" -m certifi 2>/dev/null)}"
  KAIBOT_ENV_FILE="$ENV_FILE" KAIBOT_DATA_DIR="$REPO/data/live" PYTHONPATH="$REPO/src" ${cert:+SSL_CERT_FILE="$cert"} \
    nohup "$py" -m kaibot.engine.watchdog </dev/null >> "$LOG_DIR/watchdog.log" 2>&1 &
  echo $! > "$WD_PIDFILE"
}

wd_docker() {  # 0 when the engine runs in Docker (its container kaibot-engine is up)
  command -v docker >/dev/null 2>&1 && grep -q . <<<"$(docker ps -q -f name=^kaibot-engine$ 2>/dev/null)"
}

watchdog_keep() {  # watchdog_keep ENGINE_PID WRAPPER_PID: in the background, while the engine runs
  local engine="$1" parent="$2" every="${KAIBOT_WD_KEEP_S:-60}"
  alive() { kill -0 "$engine" 2>/dev/null && kill -0 "$parent" 2>/dev/null; }
  nap() { local i; for ((i = 0; i < $1; i++)); do alive || return 1; sleep 1; done; }
  trap 'exit 0' TERM INT HUP
  nap "${KAIBOT_WD_KEEP_START_DELAY:-120}" || exit 0
  while alive; do
    if wd_docker; then
      if ! grep -q . <<<"$(docker ps -q -f name=^kaibot-watchdog$ 2>/dev/null)"; then
        say "watchdog keeper: the watchdog container is gone while the engine runs: starting it again"
        hc log "kaibot watchdog was gone on $(hostname -s) while the engine ran: started again (Docker)"
        docker run -d --rm --name kaibot-watchdog -e KAIBOT_ENV_FILE=/secrets/.env -v "$ENV_FILE:/secrets/.env:ro" \
          -v "$REPO/data/live:/data" kaibot-engine python -m kaibot.engine.watchdog >/dev/null 2>&1 ||
          say "watchdog keeper: docker run failed (retrying in $every s)"
      fi
    elif [ -f "$WD_PIDFILE" ] && ! wd_running; then
      say "watchdog keeper: the watchdog (pid $(cat "$WD_PIDFILE" 2>/dev/null)) is gone while the engine runs: starting it again"
      if wd_start; then
        say "watchdog keeper: watchdog started again (pid $(cat "$WD_PIDFILE"), log $LOG_DIR/watchdog.log)"
        hc log "kaibot watchdog was gone on $(hostname -s) while the engine ran: started again (pid $(cat "$WD_PIDFILE"))"
      fi
    fi
    nap "$every" || break
  done
  exit 0
}

keep_awake() {  # keep_awake PID
  if ! command -v caffeinate >/dev/null 2>&1; then
    say "no caffeinate on this machine (not a Mac?): nothing holds it awake while the engine runs"; return 0
  fi
  caffeinate -i -s -w "$1" </dev/null >/dev/null 2>&1 &
  KEEP_AWAKE_PID=$!
  say "keeping the Mac awake while the engine runs (caffeinate -i -s -w $1, pid $KEEP_AWAKE_PID)"
}
keep_awake_end() {
  [ -n "$KEEP_AWAKE_PID" ] || return 0
  kill "$KEEP_AWAKE_PID" 2>/dev/null; wait "$KEEP_AWAKE_PID" 2>/dev/null; KEEP_AWAKE_PID=""; return 0
}

# #643 follow-up: exit code 5, the start was refused because the run holds multi-day sleeves and this engine has no
# daily path. Every try refuses again until the .env is fixed, so the service waits before it exits (and launchd
# starts it again): one line and one alarm per try, about every 6 minutes instead of every minute. The pid lock is
# kept during the wait (service.sh status shows the run, a hand start is refused). A stop ends the wait at once.
refused_backoff() {
  local wait_s s
  wait_s="${KAIBOT_REFUSED_BACKOFF_S:-300}"
  case "$wait_s" in ''|*[!0-9]*) say "KAIBOT_REFUSED_BACKOFF_S='$wait_s' is not a number of seconds: 300 is used"
                                 wait_s=300 ;; esac
  hc fail "kaibot engine refused to start (exit code 5) on $(hostname -s): multi-day sleeves and no daily path (KAIBOT_MULTIDAY); not trading until fixed; see engine.log"
  # The line comes last, just before the wait: from it on no command substitution runs (bash 5.2 can drop a trap
  # whose signal lands while it parses one, as in `say` or the alarm's hostname)
  say "engine refused to start (exit code 5): its run holds multi-day sleeves and it has no daily path" \
      "(KAIBOT_MULTIDAY off, or no multi-day rule enabled; the ERROR line above names the fix;" \
      "docs/ops/run_engine.md). Nothing was sent, and nothing sells the held shares meanwhile. Next try in $wait_s s"
  # The caller's trap ('stopping=1') is set: a stop before or during the wait ends it. In 1 s slices: a stop whose
  # trap runs between the check and `wait` (a race a single long `wait` lost, sitting out the whole back-off) costs
  # at most one slice; a stop during `wait` interrupts it at once.
  local i
  for ((i = 0; i < wait_s && stopping == 0; i++)); do  # at least wait_s seconds (each slice is a full 1 s sleep)
    sleep 1 & s=$!
    wait "$s"
    kill "$s" 2>/dev/null; wait "$s" 2>/dev/null
  done
  return 0
}

# #852 (audit 3 O-18): is New York in the engine's day now (weekdays 09:00-16:00; a holiday counts as a session,
# so a clean exit on a holiday is restarted too, which is harmless)? Audit 6 O6-12 (#1594): from 09:00, not 09:30:
# the service starts the engine before the open, and a clean exit at 09:10 was left stopped for the whole session.
# KAIBOT_SESSION_NOW="<ISO weekday> <HHMM>" replaces the clock, so the tests do not depend on the time of day.
in_session() {
  local now="${KAIBOT_SESSION_NOW:-}" d t
  [ -n "$now" ] || now="$(TZ=America/New_York date '+%u %H%M')"
  d="${now%% *}"; t="${now##* }"
  case "$d$t" in ''|*[!0-9]*) say "KAIBOT_SESSION_NOW='$now' is not '<weekday> <HHMM>': taken as outside a session"
                              return 1 ;; esac
  [ "$d" -ge 1 ] && [ "$d" -le 5 ] && [ "$((10#$t))" -ge 900 ] && [ "$((10#$t))" -lt 1600 ]
}

run_engine() {
  if [ -f data/HOLD ]; then note_once "on hold (data/HOLD exists): not starting. ./scripts/service.sh unhold"; exit 0; fi
  # Local pid lock: one service engine per machine, even while run_engine.sh is still installing or building.
  local lock=data/live/service.pid
  if [ -f "$lock" ] && kill -0 "$(cat "$lock")" 2>/dev/null &&
     grep -q service_run <<<"$(ps -p "$(cat "$lock")" -o command= 2>/dev/null)"; then
    note_once "another service run is active (pid $(cat "$lock")): not starting"; exit 1
  fi
  if ! ./scripts/engine_guard.sh 2>/dev/null; then
    note_once "an engine is already running on this machine (started by hand?): standing by, retrying every minute"
    exit 1
  fi
  if [ "$MODE" = docker ] && ! docker info >/dev/null 2>&1; then
    note_once "waiting for Docker Desktop (Settings > General > Start Docker Desktop when you sign in)"; exit 1
  fi
  # #869 (audit 3 T-15): from here on a stop is never lost. Without a trap, a SIGINT or SIGTERM that came while a
  # foreground command ran (a command substitution of `say` or `stream_on`, between the engine's start and the trap
  # below) was dropped by bash once that command ended normally: the service sat out the engine's whole run, and a
  # stop before the engine's start killed the service and left its lock. It is remembered, then acted on.
  stopping=0
  trap 'stopping=1' INT TERM HUP
  mac_alarms
  echo $$ > "$lock"; rm -f "$NOTE" "$ENGINE_COMMIT"  # #682: run_engine.sh writes the commit of this start
  rotate "$LOG_DIR/engine.log" 10000000; rotate "$LOG_DIR/watchdog.log" 10000000
  rotate "$LOG_DIR/watchdog_keeper.log" 10000000
  rotate "$CHECKS_LOG" 10000000; rotate "$STREAM_LOG" 10000000

  local flag=() child pinger="" checks="" streamer="" keeper="" code
  case "$MODE" in docker) flag=(--docker);; python) flag=(--python);; esac
  if [ "$stopping" = 1 ]; then rm -f "$lock"; say "engine stopped (on request, before its start)"; exit 0; fi
  say "starting the engine (mode $MODE)"
  set -m  # the engine gets its own process group, so a stop reaches caffeinate, python or docker in one signal
  KAIBOT_SERVICE_RUN=$$ ./scripts/run_engine.sh ${flag[@]+"${flag[@]}"} </dev/null &  # #613: the service's own run
  child=$!
  keep_awake "$child"  # its own process group too: a stop reaches the engine, and caffeinate ends with it
  if py="$(python_for_alarms)"; then
    "$py" scripts/healthcheck.py --env-file "$ENV_FILE" watch --pid "$child" \
      --log "$LOG_DIR/engine.log" --log "$LOG_DIR/watchdog.log" </dev/null 2>>"$LOG_DIR/healthcheck.log" &
    pinger=$!
  else
    say "no python3 found: alarms are off"
  fi
  if switch KAIBOT_TICKER_CHECKS 1; then  # its own process group: the engine's stop signal does not reach it
    checks_reap
    checks_loop "$child" "$$" </dev/null >>"$CHECKS_LOG" 2>&1 &
    checks=$!
    say "ticker-check worker on (log $CHECKS_LOG)"
  fi
  watchdog_keep "$child" "$$" </dev/null >>"$LOG_DIR/watchdog_keeper.log" 2>&1 &  # #1147
  keeper=$!
  if stream_on; then  # its own process group too; off by default
    stream_reap
    stream_loop "$child" "$$" </dev/null >>"$STREAM_LOG" 2>&1 &
    streamer=$!
    say "price relay on (log $STREAM_LOG)"
  fi
  set +m

  stop() {  # same as Ctrl-C in a terminal: SIGINT to the engine's group (the engine stops cleanly, lease released)
    stopping=1; say "stop requested: stopping the engine cleanly"
    kill -INT -- "-$child" 2>/dev/null || true
    for _ in $(seq 60); do kill -0 "$child" 2>/dev/null || return 0; sleep 1; done
    say "the engine did not stop within 60 s: sending SIGTERM"
    kill -TERM -- "-$child" 2>/dev/null || true
    [ "$MODE" = docker ] && docker stop -t 20 kaibot-engine >/dev/null 2>&1
  }
  trap stop INT TERM HUP
  [ "$stopping" = 1 ] && stop  # #869: a stop that came while the engine and its helpers were being started
  while :; do  # a stop signal interrupts `wait`: keep waiting until the engine has really exited
    wait "$child"; code=$?
    kill -0 "$child" 2>/dev/null || break
  done
  # QA-Ops (#660's flaky test): the engine has exited, so a stop from here on only has to be remembered. Without a
  # trap, a SIGINT that came while a foreground command ran (the pinger's 2 s, an alarm) was dropped by bash once
  # that command ended normally, and the service sat out the whole code-5 back-off instead of stopping.
  trap 'stopping=1' INT TERM HUP
  keep_awake_end  # the engine has exited: the Mac may sleep again (the -w would end it within a second anyway)
  [ -n "$checks" ] && checks_end "$checks"
  [ -n "$streamer" ] && stream_end "$streamer"
  [ -n "$keeper" ] && kill -TERM "$keeper" 2>/dev/null  # #1147: the loop only; a watchdog it started keeps running
  [ -n "$pinger" ] && { sleep 2; kill "$pinger" 2>/dev/null; }
  if [ "$code" = 5 ] && [ "$stopping" = 0 ]; then refused_backoff; fi  # keeps the pid lock while it waits
  rm -f "$lock"
  if [ "$stopping" = 1 ]; then say "engine stopped (on request)"; exit 0; fi
  if [ "$code" = 0 ] && in_session; then  # #852: nobody asked it to stop, and the market is open: start it again
    say "engine exited cleanly without a stop request inside a session: launchd starts it again in about a minute"
    hc fail "kaibot engine exited cleanly without a stop request inside a session on $(hostname -s); restarting"
    exit 1
  fi
  if [ "$code" = 0 ]; then  # O6-12: nobody asked it to stop (a stop sets `stopping`): said, and an alarm, always
    say "engine exited cleanly without a stop request (outside a session: started again at the next weekday start)"
    hc fail "kaibot engine exited cleanly without a stop request on $(hostname -s), outside a session: not restarted until the next weekday start (./scripts/service.sh start)"
    exit 0
  fi
  if [ "$code" = 5 ]; then exit 1; fi  # refused_backoff said it and waited: launchd tries again in about a minute
  if [ "$code" = 4 ]; then  # QA-Ops (#511): the journal was refused; a restart does not cure it, so say what it is
    say "engine exited with code 4: it refused its journal (the reason is the last ERROR line of engine.log;" \
        "docs/ops/ledger.md). launchd tries again every minute; it is refused until that is fixed"
    hc fail "kaibot engine refused its journal (exit code 4) on $(hostname -s): not trading until fixed; see engine.log and docs/ops/ledger.md"
    exit 1
  fi
  say "engine exited with code $code: launchd starts it again in about a minute"
  hc fail "kaibot engine exited with code $code on $(hostname -s); restarting"
  exit 1
}

# #888 (audit 3 O-14, W-16): once a week, compare migrations/ and docs/ops/migrations_pending.md with production's
# migration history (scripts/migration_record_check.py, read-only; log logs/migration_record.log). It reads the
# history with psql through the libpq service KAIBOT_MIGRATIONS_PGSERVICE (~/.pg_service.conf; the password in
# ~/.pgpass, mode 600; never on a command line). Returns 0 when the record agrees; 3 when no service is set up yet
# (a WARNING: the daily job pings Healthchecks /log, not /fail, so a setup step the owner has not done yet does not
# ring the alarm every Saturday); 1 once it is set up and the check finds a difference or cannot read the history
# (psql cannot connect, a timeout): the /fail alarm. The record drifted twice while nothing compared it
# (docs/ops/migrations_pending.md). Audit loop R4-OPS-2: the comparison is with origin/main's files and record (a git
# fetch, no checkout): a migration is applied before the release that carries it, so the installed release's own record
# is old by design. Returns 4 when main could not be read and all there is to say is that production has migrations
# this release does not know yet, or when the live function bodies could not be read: a WARNING, nothing is known to be
# wrong and the check is not complete.
migration_record() {
  local svc rc py=.venv/bin/python; [ -x "$py" ] || py=python3
  svc="$(setting KAIBOT_MIGRATIONS_PGSERVICE '')"
  if [ -z "$svc" ]; then
    say "daily job: WARNING migration record check not set up (KAIBOT_MIGRATIONS_PGSERVICE; docs/ops/migrations_pending.md)"
    return 3
  fi
  say "daily job: migration record against production (scripts/migration_record_check.py; log logs/migration_record.log)"
  rc=0
  { echo "== $(date '+%Y-%m-%d %H:%M:%S %Z')"; "$py" scripts/migration_record_check.py --service "$svc" --against-main </dev/null; } \
    >>logs/migration_record.log 2>&1 || rc=$?
  [ "$rc" != 3 ] || return 4  # no difference found, but a part could not be judged
  [ "$rc" = 0 ] || return 1  # a difference (1) or no history read (2): set up, so a real failure, never the warning
}

# Audit 4 O-5 (#1254): GitHub starts this repository's schedules 10 to 17 hours late, so the nightly soak and the
# release gate lean on a clock that drifts. The daily job has a clock: its first run of the day (03:15 Berlin, about
# 21:15 New York, after the close) dispatches the soak (dst.yml, its nightly-soak job), and the catch-up run (07:45
# Berlin, at least an hour later) dispatches the release gate (release.yml), which then finds that soak. The
# schedules stay as the fallback. Uses the gh CLI's own login on this Mac when there is one (no key of its own; it
# needs the Actions permission); without gh or a login it says so and does nothing. Never fails the daily job.
github_repo() {  # the name to POST to: this repository (its number) under one of its two names (docs/ops/one_kaibo_folder.md)
  local n got
  for n in falconomad/kaibot falconomad/kaibo; do
    got="$(gh api "repos/$n" --jq 'select(.id == 1452606242) | .full_name' </dev/null 2>/dev/null)" || got=""
    case "$got" in falconomad/kaibot|falconomad/kaibo) echo "$got"; return 0 ;; esac
  done
  return 1
}
dispatch_ci() {
  local day mark_soak mark_rel repo=""
  day="$(date +%F)"; mark_soak="data/live/ci_soak.$day"; mark_rel="data/live/ci_release.$day"
  if ! command -v gh >/dev/null 2>&1 || ! gh auth status >/dev/null 2>&1; then
    say "daily job: CI dispatch skipped (no gh CLI login on this Mac; GitHub's own schedules start the soak and release)"
    return 0
  fi
  [ -f "$mark_rel" ] || repo="$(github_repo)" || { say "daily job: WARNING GitHub did not answer for this repository: nothing dispatched"; return 1; }
  if [ ! -f "$mark_soak" ]; then
    if gh workflow run dst.yml -R "$repo" --ref main </dev/null >/dev/null 2>&1; then
      : > "$mark_soak"; say "daily job: nightly soak dispatched on GitHub (dst.yml, main)"
    else say "daily job: WARNING the nightly soak could not be dispatched (gh workflow run dst.yml)"; return 1; fi
  elif [ ! -f "$mark_rel" ] && [ -n "$(find "$mark_soak" -mmin +60 2>/dev/null)" ]; then
    if gh workflow run release.yml -R "$repo" --ref main </dev/null >/dev/null 2>&1; then
      : > "$mark_rel"; say "daily job: release gate dispatched on GitHub (release.yml, main)"
    else say "daily job: WARNING the release gate could not be dispatched (gh workflow run release.yml)"; return 1; fi
  fi
  return 0
}

run_daily() {
  command -v caffeinate >/dev/null 2>&1 && caffeinate -i -s -w $$ &  # -s too: as the engine (keep_awake)
  local failed=() warned=() rc done_mark="data/live/daily_job.$(date +%F)"
  local bk_mark="data/live/backup_rc.$(date +%F)" bk_rc
  local w why=() bk_why=data/live/backup_why  # O8-4: the reasons the backup gave (one word a line), for Safety
  mkdir -p logs
  local first=0 waits=0; [ -f "$done_mark" ] || first=1  # O9-2: the day's first run (03:15)
  if [ ! -f "$done_mark" ]; then  # the 07:45 catch-up run does only the refresh (and a backup that failed)
    say "daily job: rotate logs"
    for f in "$LOG_DIR"/*.log logs/*.log; do [ -f "$f" ] && rotate "$f" 1; done
  fi
  # #890 follow-up: exit 3 is a local archive without its off-box copy, or (#889) without its database dump,
  # because one is not set up yet: a warning, not a failure. Once set up, a copy or a dump that fails is exit 1.
  # Audit 6 O-3 (#1551): the day's backup result is kept in $bk_mark; a failed backup (any code but 0 and 3) runs
  # again at the 07:45 catch-up instead of waiting a day, and the catch-up reports the day's backup as it stands.
  bk_rc="$(cat "$bk_mark" 2>/dev/null || true)"
  if [ ! -f "$done_mark" ] || { [ -n "$bk_rc" ] && [ "$bk_rc" != 0 ] && [ "$bk_rc" != 3 ]; }; then
    say "daily job: backup${bk_rc:+ (again: it failed with code $bk_rc earlier today)}"
    rm -f "$bk_why"
    rc=0; KAIBOT_BACKUP_WHY_FILE="$bk_why" ./scripts/backup_local.sh || rc=$?
    rm -f data/live/backup_rc.*; echo "$rc" > "$bk_mark"; bk_rc="$rc"
  fi
  case "$bk_rc" in
    0|"") ;;  # "": a day's mark from before #1551 (the backup ran; its result was reported then)
    3) warned+=("backup without off-box copy or database dump (not set up: ./scripts/backup_local.sh --setup)") ;;
    *) failed+=(backup)
       while IFS= read -r w; do why+=("$w"); done < <(sort -u "$bk_why" 2>/dev/null) ;;
  esac
  if [ ! -f "$done_mark" ]; then
    # #1104 (#837 decision 2): the read-only journal copy for the runner's own user (group kaibot-trials, 640); only
    # when that group exists. Never fails the daily job: one line, a WARNING at most
    { [ -x .venv/bin/python ] && .venv/bin/python scripts/share_journal.py || python3 scripts/share_journal.py; } \
      </dev/null 2>&1 | while IFS= read -r line; do say "daily job: $line"; done || true
    rm -f data/live/daily_job.*; : > "$done_mark"
  fi
  if switch KAIBOT_DAILY_FETCH 1; then  # the service's environment or the .env; an explicit 0 or 1
    # #206: the multi-day rule decides on these bars (docs/ops/paper_start.md); resumable, skips what it has
    say "daily job: refresh the daily bar store (scripts/fetch_daily.sh; log logs/fetch_daily.log)"
    { echo "== $(date '+%Y-%m-%d %H:%M:%S %Z')"; ./scripts/fetch_daily.sh </dev/null; } >>logs/fetch_daily.log 2>&1 || {
      rc=$?
      # O9-2 (audit 8, round 2): the 03:15 run of a night with a late price ends with 1 by design, and the 07:45 run
      # completes it. Before 07:45 that is a wait, not a failure: no alarm, no line on Safety. A hold (4: a mass vendor
      # revision, #1526) needs a person at once. A first run later in the day (a login) has no second one: a failure.
      if [ "$rc" != 4 ] && [ "$first" = 1 ] && [ "$(date +%H%M)" -lt 0730 ]; then
        waits=1; warned+=("daily prices not complete yet (exit $rc): asked again at 07:45")
      else failed+=(fetch_daily); [ "$rc" != 4 ] || why+=(prices_held); fi; }
    # #1015: the custom lists' history requests (kaibot.history_request, migration 0062), queued from the dashboard:
    # the same fetch as the index names, right after it and under the same lock. Exit 3: 0062 not applied yet
    if switch KAIBOT_CUSTOM_HISTORY 1; then
      local py=.venv/bin/python; [ -x "$py" ] || py=python3
      say "daily job: custom-list history (scripts/fetch_custom_history.py; log logs/custom_history.log)"
      rc=0
      { echo "== $(date '+%Y-%m-%d %H:%M:%S %Z')"; "$py" scripts/fetch_custom_history.py --env "$ENV_FILE" </dev/null; } \
        >>logs/custom_history.log 2>&1 || rc=$?
      case "$rc" in
        0) ;;
        3) warned+=("custom-list history waits for migration 0062 (docs/ops/migrations_pending.md)") ;;
        *) failed+=(custom_history) ;;
      esac
    fi
  fi
  # #891 (audit 3 O-9): the Alpha Vantage night batch, once a day, under the service (its PATH, this job's ping)
  # instead of a third launchd agent; after the bar refresh, which leaves the .venv it runs on. It installs nothing.
  local av_mark="data/live/av_earnings.$(date +%F)"
  if switch KAIBOT_AV_EARNINGS 1 && [ ! -f "$av_mark" ]; then
    say "daily job: Alpha Vantage earnings (scripts/fetch_av_earnings.sh; log logs/av_earnings.log)"
    rc=0
    { echo "== $(date '+%Y-%m-%d %H:%M:%S %Z')"; ./scripts/fetch_av_earnings.sh --remove-old-agent; \
      ./scripts/fetch_av_earnings.sh; } </dev/null >>logs/av_earnings.log 2>&1 || rc=$?
    if [ "$rc" = 0 ]; then rm -f data/live/av_earnings.*; : > "$av_mark"; else failed+=(av_earnings); fi
  fi
  if switch KAIBOT_NOTICES 0; then  # #378: the dashboard's market notices; off unless 1. Never fails the daily job
    local py=.venv/bin/python; [ -x "$py" ] || py=python3
    say "daily job: market notices (scripts/publish_notices.py; log logs/notices.log)"
    { echo "== $(date '+%Y-%m-%d %H:%M:%S %Z')"; "$py" scripts/publish_notices.py --write --env "$ENV_FILE" </dev/null; } \
      >>logs/notices.log 2>&1 || say "market notices not published (see logs/notices.log); the daily job goes on"
  fi
  # QA-Ops (5 Dec 2026): the auto-release job's installed copy follows the release the engine runs steadily
  # (scripts/auto_release.py --refresh-install: only when installed, the engine steady on its verified pin, and the
  # copy differs). Copies older than 6 Dec cannot update themselves; this is how the first new copy arrives without
  # the owner re-running install_auto_release.sh. Never fails the daily job: a WARNING at most.
  local ar_home="${KAIBOT_AUTO_RELEASE_HOME:-$HOME/Library/Application Support/kaibot/auto-release}"
  if [ -f "$ar_home/auto_release.py" ]; then
    local arpy=.venv/bin/python; [ -x "$arpy" ] || arpy=python3
    rc=0; KAIBOT_AUTO_RELEASE_HOME="$ar_home" "$arpy" scripts/auto_release.py --repo "$REPO" --refresh-install \
      </dev/null 2>&1 | while IFS= read -r line; do say "daily job: $line"; done || rc=$?
    [ "$rc" = 0 ] || warned+=("auto-release job not refreshed (exit $rc; see daily.log)")
  fi
  # #376: the new-listing watch's agent arrives with the release, without anyone running the installer: it is
  # written and loaded when missing or different, and left alone otherwise. macOS only; never fails the daily job.
  if [ "$(uname -s)" = Darwin ] && [ -f scripts/install_service.sh ]; then
    rc=0; bash scripts/install_service.sh --only collect-alt </dev/null 2>&1 |
      while IFS= read -r line; do say "daily job: $line"; done || rc=$?
    [ "$rc" = 0 ] || warned+=("new-listing watch agent not installed (exit $rc; see daily.log)")
  fi
  dispatch_ci || warned+=("the nightly soak or release could not be started on GitHub (see daily.log)")
  if [ "$(date +%u)" = "${KAIBOT_MIGRATIONS_WEEKDAY:-6}" ]; then  # #888 (audit 3 O-14): Saturdays, after the week's applies
    rc=0; migration_record || rc=$?
    case "$rc" in
      0) ;;
      3) warned+=("migration record check not set up (KAIBOT_MIGRATIONS_PGSERVICE; docs/ops/migrations_pending.md)") ;;
      4) warned+=("the migration record could not be checked in full: GitHub's main or the database's functions could not be read (logs/migration_record.log)") ;;
      *) failed+=(migration_record) ;;
    esac
  fi
  local warn=""
  if [ "${#warned[@]}" -gt 0 ]; then for w in "${warned[@]}"; do warn="$warn; WARNING: $w"; done; fi
  mac_alarms
  mac_file daily_job.json "{\"at\": \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\", \"failed\": $(json_words ${failed[@]+"${failed[@]}"}), \"why\": $(json_words ${why[@]+"${why[@]}"})}"
  # Audit 6 O-10 (#1558) and O-3 (#1551): with a check of its own (HEALTHCHECKS_DAILY_URL, always_on.md), the nightly
  # job pings success only when nothing failed AND the backup wrote its verified off-box copy (exit 0); anything else
  # is /fail there, and stays red until the next good night, since nothing else pings that check. A night the job
  # does not run at all turns it red by itself. The engine's check then gets only a /log line: a /fail there was
  # turned green by the engine watcher's next success ping within 5 minutes. Without the setting: as before.
  if [ -n "$(setting HEALTHCHECKS_DAILY_URL "")" ]; then
    if [ "${#failed[@]}" -eq 0 ] && [ "$waits" = 1 ]; then  # neither good nor bad yet: the 07:45 run answers
      say "daily job finished$warn"; hc --check daily log "kaibot daily job on $(hostname -s)$warn"
    elif [ "${#failed[@]}" -eq 0 ] && [ "${bk_rc:-0}" = 0 ]; then
      say "daily job finished$warn"; hc --check daily success "kaibot daily job finished on $(hostname -s)$warn"
    else
      say "daily job FAILED: ${failed[*]:-backup not set up}$warn"
      hc --check daily fail "kaibot daily job failed on $(hostname -s): ${failed[*]:-backup without its off-box copy}$warn"
      hc log "kaibot daily job failed (its own check, HEALTHCHECKS_DAILY_URL, is red): ${failed[*]:-backup}$warn"
      [ "${#failed[@]}" -eq 0 ] || exit 1
    fi
  elif [ "${#failed[@]}" -eq 0 ]; then
    say "daily job finished$warn"; hc log "kaibot daily job finished on $(hostname -s)$warn"
  else say "daily job FAILED: ${failed[*]}$warn"; hc fail "kaibot daily job failed: ${failed[*]}$warn"; exit 1; fi
}

# #376 (S102): the new-listing watch, a shadow collector (the engine never reads data/alt/listings). launchd starts it
# at 00:45 and 08:15 and at login (com.kaibot.collect-alt, install_service.sh); it collects once per Mac day (the
# mark is written after a run that exits 0, so a failed run is tried again at the next start). Its outcome goes to
# Healthchecks as a /log ping, never /fail: a missed night of the watch is not an engine alarm.
run_collect_alt() {
  local mark="data/live/collect_alt.$(date +%F)" py=.venv/bin/python rc=0
  mkdir -p logs
  if ! switch KAIBOT_COLLECT_ALT 1; then say "new-listing watch: off (KAIBOT_COLLECT_ALT=0)"; exit 0; fi
  if [ -f "$mark" ]; then say "new-listing watch: already collected today ($mark)"; exit 0; fi
  if [ ! -x "$py" ]; then
    say "new-listing watch: no .venv in $REPO (./scripts/run_engine.sh --prepare makes it): not collected"
    hc log "kaibot new-listing watch on $(hostname -s): WARNING: not collected (no .venv)"; exit 0
  fi
  command -v caffeinate >/dev/null 2>&1 && caffeinate -i -s -w $$ &
  say "new-listing watch: scripts/collect_alt.py --source listings (log logs/collect_alt.log)"
  { echo "== $(date '+%Y-%m-%d %H:%M:%S %Z')"
    "$py" scripts/collect_alt.py --env "$ENV_FILE" --source listings </dev/null; } >>logs/collect_alt.log 2>&1 || rc=$?
  if [ "$rc" = 0 ]; then
    rm -f data/live/collect_alt.*; : > "$mark"
    say "new-listing watch: collected"; hc log "kaibot new-listing watch collected on $(hostname -s)"
  else
    say "new-listing watch: collect_alt.py exited with code $rc (see logs/collect_alt.log); tried again at the next start"
    hc log "kaibot new-listing watch on $(hostname -s): WARNING: collect_alt.py exited with code $rc"
  fi
  exit 0
}

case "${1:-}" in
  engine) run_engine ;;
  daily) run_daily ;;
  collect-alt) run_collect_alt ;;
  *) sed -n '2,15p' "$0"; exit 2 ;;
esac
