#!/usr/bin/env bash
# Day-to-day control of the always-on engine (issue #121; install first with ./scripts/install_service.sh).
#   ./scripts/service.sh status    is it running (engine, ticker-check worker, price relay), which release, last log lines
#   ./scripts/service.sh stop      stop cleanly for today (starts again next weekday 15:00 or at login)
#   ./scripts/service.sh start     start now
#   ./scripts/service.sh restart   stop cleanly, then start (e.g. after ./scripts/release.sh)
#   ./scripts/service.sh hold      stop and stay stopped until "unhold" (survives reboots and 15:00 starts)
#   ./scripts/service.sh unhold    remove the hold and start
#   ./scripts/service.sh logs      follow the engine log
# stop and hold record a planned stop in Supabase first (scripts/planned_stop.py, #852), so the alarms off the Mac do
# not page for it; start, restart and unhold clear it. Not recorded (no key, no network): said, and the stop goes on.
set -uo pipefail
cd "$(dirname "$0")/.."
DOMAIN="gui/$(id -u)"; JOB="$DOMAIN/com.kaibot.engine"
LOG_DIR="${KAIBOT_LOG_DIR:-$HOME/Library/Logs/kaibot}"
running() { grep -q 'state = running' <<<"$(launchctl print "$JOB" 2>/dev/null)"; }
loaded() { launchctl print "$JOB" >/dev/null 2>&1 || { echo "Not installed: run ./scripts/install_service.sh"; exit 1; }; }
planned() {  # planned stop|clear [--hold]: never fatal
  local py=.venv/bin/python; [ -x "$py" ] || py=python3
  "$py" scripts/planned_stop.py "$@" --env-file "${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}" \
    --start-hour "${KAIBOT_START_HOUR:-13}" || true  # O6-11: 13:00, install_service.sh's start hour
}
stop() {  # stop [--hold]
  running || { echo "The service engine is not running."; return 0; }
  planned stop "$@"
  echo "Stopping cleanly (up to 90 s)…"; launchctl kill SIGINT "$JOB"
  for _ in $(seq 90); do running || { echo "Stopped."; return 0; }; sleep 1; done
  echo "Still running after 90 s: see ./scripts/service.sh logs"; return 1
}
case "${1:-status}" in
  status)  # look-only (#832, #904): no git maintenance or gc from the git calls below (release.sh --show)
    export GIT_CONFIG_PARAMETERS="${GIT_CONFIG_PARAMETERS:+$GIT_CONFIG_PARAMETERS }'maintenance.auto'='false' 'gc.auto'='0'"
    loaded
    if running; then echo "engine service: running (pid $(launchctl print "$JOB" | awk '/^\tpid =/ {print $3}'))"
    else echo "engine service: not running$( [ -f data/HOLD ] && echo ' (on hold: ./scripts/service.sh unhold)')"; fi
    # the ticker-check worker beside the engine (scripts/service_run.sh; answers the dashboard's ticker checks)
    CPID="$(cat data/live/ticker_checks.pid 2>/dev/null)"
    if [ -n "$CPID" ] && grep -q run_ticker_checks <<<"$(ps -p "$CPID" -o command= 2>/dev/null)"; then
      echo "ticker checks: running (pid $CPID, log $LOG_DIR/ticker_checks.log)"
    else echo "ticker checks: not running$(running && echo " (starting or waiting: see $LOG_DIR/ticker_checks.log)")"; fi
    [ -s "$LOG_DIR/ticker_checks.log" ] && echo "  last: $(tail -n 1 "$LOG_DIR/ticker_checks.log" | cut -c1-160)"
    # the price relay beside the engine (scripts/price_stream.py; only with KAIBOT_PRICE_STREAM=on in the .env)
    SPID="$(cat data/live/price_stream.pid 2>/dev/null)"
    if [ -n "$SPID" ] && grep -q price_stream <<<"$(ps -p "$SPID" -o command= 2>/dev/null)"; then
      echo "price relay: running (pid $SPID, log $LOG_DIR/price_stream.log)"
    else echo "price relay: not running (on only with KAIBOT_PRICE_STREAM=on; log $LOG_DIR/price_stream.log)"; fi
    [ -s "$LOG_DIR/price_stream.log" ] && echo "  last: $(tail -n 1 "$LOG_DIR/price_stream.log" | cut -c1-160)"
    echo "engines on this machine:$(./scripts/engine_guard.sh --list | tr '\n' ' ')"
    bash scripts/release.sh --show | sed -n '1,3p'
    echo "--- last lines of $LOG_DIR/engine.log"; tail -n 8 "$LOG_DIR/engine.log" 2>/dev/null ;;
  stop) loaded; stop ;;
  start) loaded; rm -f data/live/service.note; launchctl kickstart "$JOB" && planned clear &&
         echo "Started: ./scripts/service.sh logs" ;;
  restart) loaded; stop && launchctl kickstart "$JOB" && planned clear && echo "Restarted." ;;
  hold) loaded; mkdir -p data; date -u +%FT%TZ > data/HOLD; stop --hold; echo "On hold until ./scripts/service.sh unhold" ;;
  unhold) loaded; rm -f data/HOLD data/live/service.note; launchctl kickstart "$JOB" && planned clear &&
          echo "Hold removed, started." ;;
  logs) tail -n 50 -F "$LOG_DIR/engine.log" ;;
  *) sed -n '2,9p' "$0"; exit 2 ;;
esac
