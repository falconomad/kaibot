#!/usr/bin/env bash
# S40 outage drill on this machine, PAPER ONLY: kill the running engine, watch the fail-safes notice, restart it
# with run_engine.sh and time how long it takes to be healthy again. Runbook: docs/ops/outage_drill.md.
#
#   ./scripts/outage_drill.sh --dry-run        checks + plan only; stops nothing (read-only heartbeat select)
#   ./scripts/outage_drill.sh                  the real drill (outside 09:30-16:00 ET)
#   ./scripts/outage_drill.sh --during-session the real drill while the market is open (loud warning)
# Options: --graceful   stop with SIGTERM instead of a crash (SIGKILL)
#          --no-wait    restart at once instead of waiting for the watchdog / a stale heartbeat
#          --timeout S  give up waiting for a healthy heartbeat after S seconds (default 600)
# With the always-on service running (docs/ops/always_on.md) the drill starts nothing: launchd does, and the time is taken
# from the kill to the first new healthy heartbeat. --graceful is refused then (after a clean stop launchd may leave it off).
# PASS: restart -> fresh heartbeat (<= 30 s old, newer than the restart) with account_clean true, in < 300 s.
# Exit codes: 0 PASS (or dry run OK), 1 FAIL, 2 refused.
set -euo pipefail
cd "$(dirname "$0")/.."

PAPER_URL="https://paper-api.alpaca.markets"
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
DRY=0; DURING=0; SIG=KILL; WAIT=1; TIMEOUT=600; PASS_S=300; FRESH_S=30; STALE_S=90
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) DRY=1;; --during-session) DURING=1;; --graceful) SIG=TERM;; --no-wait) WAIT=0;;
    --timeout) TIMEOUT="${2:?--timeout needs seconds}"; shift;;
    -h|--help) sed -n '2,16p' "$0"; exit 0;;
    *) echo "unknown option: $1" >&2; exit 2;;
  esac
  shift
done

say() { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
refuse() { echo "REFUSED: $*" >&2; exit 2; }

# Read a setting the way kaibot.engine.config does: the environment wins, then the first KEY= line of the .env.
env_get() {
  local k="$1"
  if [ -n "${!k:-}" ]; then printf '%s' "${!k}"; return 0; fi
  [ -f "$ENV_FILE" ] || return 0
  python3 - "$ENV_FILE" "$k" <<'PY'
import sys
path, key = sys.argv[1:]
for line in open(path, encoding="utf-8"):
    if "=" in line and not line.lstrip().startswith("#"):
        k, v = line.split("=", 1)
        if k.strip() == key:
            print(v.split(" #")[0].strip().strip('"').strip("'"), end="")
            break
PY
}

# ---------- 1. paper only ----------
BASE="$(env_get ALPACA_BASE_URL)"; BASE="${BASE:-$PAPER_URL}"; BASE="${BASE%/}"
[ "$BASE" = "$PAPER_URL" ] || refuse "ALPACA_BASE_URL is '$BASE', not the paper endpoint $PAPER_URL. Paper only."
say "broker: $PAPER_URL (paper)"

# ---------- 2. not during the session unless asked ----------
DOW="$(TZ=America/New_York date +%u)"; HM="$(TZ=America/New_York date +%H%M)"
if [ "$DOW" -le 5 ] && [ $((10#$HM)) -ge 930 ] && [ $((10#$HM)) -lt 1600 ]; then
  IN_SESSION=1
  [ "$DURING" = 1 ] || refuse "it is $(TZ=America/New_York date +%H:%M) ET on a weekday (09:30-16:00 is the session). \
Run the drill after the close, or pass --during-session if you really mean it."
  # The day's own close from the repository's calendar (13:00 ET on a half day), less ten minutes. Not read: refused.
  PY=.venv/bin/python; [ -x "$PY" ] || PY=python3
  LAST="$(PYTHONPATH=src "$PY" -c '
import sys
from datetime import date, timedelta
from kaibot.ingest import nyse_sessions as nyse
d = date.fromisoformat(sys.argv[1])
print(f"{(nyse.close_utc(d) - timedelta(minutes=10)).astimezone(nyse.ET):%H%M}" if nyse.is_session(d) else "closed")
' "$(TZ=America/New_York date +%F)" 2>/dev/null)" || LAST=""
  case "$LAST" in
    closed) refuse "the exchange is closed today: there is no session to drill in. Run it after 16:00 ET.";;
    [0-2][0-9][0-5][0-9]) ;;
    *) refuse "today's close could not be read from the calendar (src/kaibot/ingest/nyse_sessions.py).";;
  esac
  cat <<EOF
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
!!  DRILL DURING THE SESSION (paper account). The engine will be killed while the  !!
!!  market is open: the watchdog will CANCEL unfilled entry orders, open positions   !!
!!  keep only their broker-held stops/targets, and no new entries happen until the  !!
!!  restart. Do not do this after ${LAST:0:2}:${LAST:2} ET (the flatten, then the dead-man).     !!
!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!
EOF
  [ "$((10#$HM))" -lt "$((10#$LAST))" ] || refuse "too close to today's close, or after it: the last start is ${LAST:0:2}:${LAST:2} ET \
(the flatten and the dead-man follow)."
  if [ "$DRY" = 0 ]; then say "starting in 10 s: Ctrl-C to abort"; sleep 10; fi
else
  IN_SESSION=0
fi

# ---------- 3. Supabase heartbeat (read-only select; keys never printed or put on a command line) ----------
SB_URL="$(env_get SUPABASE_URL)"
[ -n "$SB_URL" ] || SB_URL="$(PYTHONPATH=src python3 -c 'from kaibot.engine.config import DEFAULT_SUPABASE_URL as u; print(u)')"
SB_URL="${SB_URL%/}"
SB_KEY="$(env_get SUPABASE_SERVICE_KEY)"; [ -n "$SB_KEY" ] || SB_KEY="$(env_get SUPABASE_SERVICE_ROLE_KEY)"
[ -n "$SB_KEY" ] || refuse "no SUPABASE_SERVICE_KEY in the environment or $ENV_FILE"
PROC="$(env_get KAIBOT_ENGINE_NAME)"; PROC="${PROC:-engine}"

# Prints "<age_s> <ts_epoch> <account_clean> <state>" or "none".
heartbeat() {
  local body
  body="$(printf 'header = "apikey: %s"\nheader = "Authorization: Bearer %s"\n' "$SB_KEY" "$SB_KEY" |
          curl -sS --max-time 10 -K - -H "Accept-Profile: kaibot" \
            "$SB_URL/rest/v1/heartbeat?process=eq.$PROC&select=ts,detail")" || { echo "none"; return 0; }
  printf '%s' "$body" | python3 -c '
import json, sys
from datetime import UTC, datetime
try:
    rows = json.load(sys.stdin)
    r = rows[0]
    ts = datetime.fromisoformat(r["ts"].replace("Z", "+00:00"))
    d = r.get("detail") or {}
    clean = {True: "true", False: "false"}.get(d.get("account_clean"), "unknown")
    print(round((datetime.now(UTC) - ts).total_seconds(), 1), int(ts.timestamp()), clean, d.get("state", "?"))
except Exception:
    print("none")'
}

# ---------- 4. exactly one engine on this machine ----------
ENGINES="$(./scripts/engine_guard.sh --list || true)"
KIND=""; ID=""
if grep -q '^compose ' <<<"$ENGINES"; then KIND=compose; ID="$(grep '^compose ' <<<"$ENGINES" | head -1 | cut -d' ' -f2)"
elif grep -q '^docker ' <<<"$ENGINES"; then KIND=docker; ID=kaibot-engine
elif grep -q '^python ' <<<"$ENGINES"; then KIND=python; ID="$(grep '^python ' <<<"$ENGINES" | head -1 | cut -d' ' -f2)"; fi
N_CONTAINERS="$(grep -cE '^(docker|compose) ' <<<"$ENGINES" || true)"
N_PY="$(grep -c '^python ' <<<"$ENGINES" || true)"
# On Linux a container's processes are also visible to ps; on the Mac (Docker Desktop VM) they are not.
if [ "$N_CONTAINERS" -gt 1 ] || { [ "$N_CONTAINERS" = 0 ] && [ "$N_PY" -gt 1 ]; }; then
  printf '%s\n' "$ENGINES" >&2; refuse "more than one engine is running. Stop the extra one first."
fi
if [ -z "$KIND" ]; then
  [ "$DRY" = 1 ] || refuse "no engine is running here. Start it with ./scripts/run_engine.sh, then run the drill."
  say "no engine running (dry run: continuing with the plan for Python mode)"; KIND=python; ID="<pid>"
fi
say "engine: $KIND $ID"
OLD="$(grep "^$KIND " <<<"$ENGINES" | head -1 || true)"

# R2-OPS-3: the always-on service starts the engine again by itself, as run_engine.sh asks it (#613)
service_runs() {
  local p; p="$(cat data/live/service.pid 2>/dev/null || true)"
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null &&
     grep -q service_run <<<"$(ps -p "$p" -o command= 2>/dev/null)"; then return 0; fi
  command -v launchctl >/dev/null 2>&1 &&
    grep -q 'state = running' <<<"$(launchctl print "gui/$(id -u)/com.kaibot.engine" 2>/dev/null)"
}
SERVICE=0; if service_runs; then SERVICE=1; fi
if [ "$SERVICE" = 1 ]; then
  say "the always-on service runs this engine: launchd will start it again, this drill starts nothing"
  [ "$SIG" = KILL ] || refuse "--graceful with the always-on service: after a clean stop launchd may leave the engine off. \
Run the drill without it, or use ./scripts/service.sh restart."
fi

read -r AGE _ CLEAN STATE <<<"$(heartbeat)" || true
if [ "${AGE:-none}" = none ]; then
  [ "$DRY" = 1 ] || refuse "cannot read the $PROC heartbeat from Supabase."
  say "heartbeat: could not read it (dry run: continuing)"
else
  say "heartbeat before: ${AGE} s old, state=$STATE, account_clean=$CLEAN"
  if [ "$DRY" = 0 ] && { [ "${AGE%.*}" -gt "$FRESH_S" ] || [ "$CLEAN" != true ]; }; then
    refuse "the engine is not healthy before the drill (fix that first; see docs/ops/outage_drill.md)."
  fi
fi

mkdir -p logs
case "$KIND" in
  docker)  STOP=(docker kill --signal "$SIG" kaibot-engine); RESTART=(./scripts/run_engine.sh --docker);;
  compose) STOP=(docker compose kill -s "$SIG" engine); RESTART=(docker compose start engine);;
  python)  STOP=(kill "-$SIG" "$ID"); RESTART=(./scripts/run_engine.sh --python);;
esac

if [ "$DRY" = 1 ]; then
  echo "Plan (dry run, nothing is stopped):"
  echo "  T0 stop the engine:        ${STOP[*]}"
  if [ "$SERVICE" = 1 ]; then
    echo "  start nothing:             launchd starts the engine again (the always-on service)"
    echo "  poll the heartbeat until:  <= ${FRESH_S} s old, newer than the stop, account_clean=true (timeout ${TIMEOUT} s)"
    echo "  PASS if T0 -> healthy < ${PASS_S} s"
    exit 0
  fi
  if [ "$IN_SESSION" = 1 ]; then echo "  wait for the watchdog:     'engine heartbeat ... s old' in its log (~105 s)"
  else echo "  wait for a stale beat:     heartbeat older than ${STALE_S} s (watchdog idles outside the session)"; fi
  if [ "$KIND" = compose ]; then echo "  T1 restart:                ${RESTART[*]}"
  else echo "  T1 restart:                nohup ${RESTART[*]} >> logs/engine.log 2>&1 &"; fi
  echo "  poll the heartbeat until:  <= ${FRESH_S} s old, newer than T1, account_clean=true (timeout ${TIMEOUT} s)"
  echo "  PASS if T1 -> healthy < ${PASS_S} s"
  exit 0
fi

# ---------- 5. T0: stop the engine ----------
T0="$(date +%s)"; WD_OFF=0; [ -f logs/watchdog.log ] && WD_OFF="$(wc -c < logs/watchdog.log | tr -d ' ')"
say "T0: stopping the engine (${STOP[*]})"
"${STOP[@]}" >/dev/null
BAD=""  # why this run proves nothing, whatever the heartbeat says later
if [ "$SERVICE" = 1 ]; then  # launchd may be quick: the killed engine must be gone, not every engine
  gone() { ! grep -qxF "$OLD" <<<"$(./scripts/engine_guard.sh --list)"; }
  for _ in $(seq 1 30); do gone && break; sleep 1; done
  gone || { echo "FAIL: the engine did not stop" >&2; exit 1; }
else
  for _ in $(seq 1 30); do ./scripts/engine_guard.sh >/dev/null 2>&1 && break; sleep 1; done
  ./scripts/engine_guard.sh || { echo "FAIL: the engine did not stop" >&2; exit 1; }
fi
if [ "$KIND" = docker ] && [ "$SERVICE" = 0 ]; then  # run_engine.sh starts it with --rm: wait until the name is free again
  for _ in $(seq 1 30); do [ -z "$(docker ps -aq -f name=^kaibot-engine$)" ] && break; sleep 1; done
fi
say "engine stopped"

# ---------- 6. wait for the fail-safes to notice ----------
watchdog_saw_it() {
  case "$KIND" in
    python) [ -f logs/watchdog.log ] && grep -q "engine heartbeat .* s old" <<<"$(tail -c "+$((WD_OFF + 1))" logs/watchdog.log)";;
    docker) grep -q "engine heartbeat .* s old" <<<"$(docker logs --since "$T0" kaibot-watchdog 2>&1)";;
    compose) grep -q "engine heartbeat .* s old" <<<"$(docker compose logs --no-log-prefix --since "$T0" watchdog 2>&1)";;
  esac
}
if [ "$WAIT" = 1 ] && [ "$SERVICE" = 0 ]; then
  if [ "$IN_SESSION" = 1 ]; then
    say "waiting for the watchdog to log the stale heartbeat (normally ~105 s)"
    seen=0
    for _ in $(seq 1 48); do watchdog_saw_it && { seen=1; break; }; sleep 5; done
    if [ "$seen" = 1 ]; then say "watchdog: stale heartbeat seen ($(( $(date +%s) - T0 )) s after T0)"
    else say "WARNING: no watchdog stale log within 240 s: is the watchdog running? (see the runbook)"; fi
  else
    say "market closed: the watchdog only acts in the session; waiting for the heartbeat to go stale (> ${STALE_S} s)"
    seen=0
    for _ in $(seq 1 60); do
      read -r AGE _ _ _ <<<"$(heartbeat)" || true
      if [ "${AGE:-none}" != none ] && [ "${AGE%.*}" -gt "$STALE_S" ]; then seen=1; break; fi
      sleep 5
    done
    if [ "$seen" = 1 ]; then say "heartbeat ${AGE} s old: the dashboard now shows Engine offline"
    else
      if [ "${AGE:-none}" = none ]; then BAD="the heartbeat could not be read, so nobody saw it go stale"
      else BAD="the heartbeat never went stale after the stop (${AGE} s old): an engine kept running or came back by itself"; fi
      say "$BAD"
    fi
  fi
fi

# ---------- 7. T1: restart ----------
T1="$(date +%s)"; CHILD=""; OURS=1  # OURS: this drill made the start it times (or, with the service, launchd did)
if [ "$SERVICE" = 1 ]; then
  say "T1: stopped after $((T1 - T0)) s; waiting for launchd to start the engine again"
elif ! ./scripts/engine_guard.sh >/dev/null 2>&1; then  # nothing to start, so nothing to time
  OURS=0; BAD="something else started an engine before this drill did (the always-on service?)${BAD:+; $BAD}"
  say "T1: $BAD"
else
  say "T1: restarting (${RESTART[*]}) after $((T1 - T0)) s down"
  if [ "$KIND" = compose ]; then
    "${RESTART[@]}" >/dev/null || { OURS=0; BAD="the start command failed: ${RESTART[*]}"; }
  else nohup "${RESTART[@]}" >> logs/engine.log 2>&1 & CHILD=$!; echo "  engine log: logs/engine.log (pid $CHILD)"; fi
fi
# run_engine.sh stays in front of its engine: once it has ended, that start was refused or failed
start_ended() { [ -n "$CHILD" ] && ! kill -0 "$CHILD" 2>/dev/null; }

# ---------- 8. poll until healthy ----------
T2=""
# with the service: the second after the stop at the earliest, so the killed engine's last beat never counts
SINCE="$T1"; [ "$SERVICE" = 0 ] || SINCE=$((T1 + 1))
while [ "$OURS" = 1 ] && [ $(( $(date +%s) - T1 )) -lt "$TIMEOUT" ]; do
  read -r AGE TS CLEAN STATE <<<"$(heartbeat)" || true
  if start_ended; then OURS=0
    BAD="the start was refused or ended at once: read the end of logs/engine.log${BAD:+; $BAD}"; break
  fi
  if [ "${AGE:-none}" != none ]; then
    printf '  +%3ss heartbeat %ss old, state=%s, account_clean=%s\n' "$(( $(date +%s) - T1 ))" "$AGE" "$STATE" "$CLEAN"
    if [ "$TS" -ge "$SINCE" ] && [ "${AGE%.*}" -le "$FRESH_S" ] && [ "$CLEAN" = true ]; then T2="$(date +%s)"; break; fi
  fi
  sleep 5
done
N_AFTER="$(./scripts/engine_guard.sh --list | grep -cE '^(docker|compose|python) ' || true)"

echo
echo "Outage drill $(date -u +%Y-%m-%dT%H:%M:%SZ) ($KIND mode, SIG$SIG, $([ "$IN_SESSION" = 1 ] && echo in || echo outside) session)"
if [ "$OURS" = 0 ]; then
  echo "FAIL: no recovery was measured: $BAD."
  [ "$N_AFTER" -ge 1 ] || echo "No engine runs now: start it (docs/ops/run_engine.md)."
  exit 1
fi
if [ "$SERVICE" = 1 ]; then
  echo "  started again by:     the always-on service (launchd), not by this drill"
  FROM="$T0"; SPAN="T0 -> ok"
else
  echo "  down (T0 -> T1):      $((T1 - T0)) s"
  FROM="$T1"; SPAN="T1 -> ok"
fi
if [ -z "$T2" ]; then
  echo "  recovery ($SPAN):  none within ${TIMEOUT} s"
  echo "FAIL: no fresh heartbeat with account_clean=true. See docs/ops/outage_drill.md, 'On FAIL'."
  [ "$SERVICE" = 0 ] || echo "The engine may still be off: ./scripts/service.sh status; ./scripts/service.sh start starts it."
  exit 1
fi
echo "  recovery ($SPAN):  $((T2 - FROM)) s   (pass < ${PASS_S} s)"
[ "$N_AFTER" -ge 1 ] || say "WARNING: no engine process seen after the restart"
if [ -n "$BAD" ]; then echo "FAIL: $BAD. The engine runs again."; exit 1; fi
if [ $((T2 - FROM)) -lt "$PASS_S" ]; then echo "PASS"; exit 0; fi
echo "FAIL: recovery took $((T2 - FROM)) s. See docs/ops/outage_drill.md, 'On FAIL'."; exit 1
