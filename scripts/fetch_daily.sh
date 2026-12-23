#!/usr/bin/env bash
# Download the daily bar store (story S84, issue #124): RAW daily bars 2016 -> the last complete session for SPY,
# the 11 sector ETFs and the 288 stocks of config/universe_history.yaml, Alpaca's corporate actions (splits and
# dividends), then the offline checks. Every other company of the point-in-time S&P 500 (former members, current
# members outside the universe file) is downloaded too, as of a date inside its life, from the checkout's own
# membership (--pit-universe, #847): an index change committed today is fetched tonight. KAIBOT_FORMER_MEMBERS=<csv>
# asks the lines of that file instead (story S83: `symbol,asof_date`).
# The live engine reads this store every evening: what it writes is live data (audit 3, D-18).
# Resumable: stop with Ctrl-C and run it again, finished symbols are skipped. Keeps the Mac awake while it runs.
#   ./scripts/fetch_daily.sh            download + check: about 7 minutes and 180 MB of transfer for today's 300
#                                       symbols (about 17 minutes while the engine runs); 50 MB on disk
#   ./scripts/fetch_daily.sh --status   show what is stored and exit
#   ./scripts/fetch_daily.sh --check    only the offline checks (no keys, no network, no .env)
#   ./scripts/fetch_daily.sh --write-manifest   list the store's keys in data/daily/keys.csv from its own files
#                                       (#846; offline, no keys, read-only towards the bars; every download does it too)
#   ./scripts/fetch_daily.sh --confirm-revisions   #1526 (D6-5): close a revision hold after checking
#                                       data/daily/revisions.csv; the next run writes the fetch-complete marker again
# Exit code of a run or --check: 0 fine (warnings, and errors older than the engine's 600-day window, are listed
# only), 3 a bar inside that window fails a hard integrity check, 4 the store is held after a mass vendor revision
# (#1526: no fetch-complete marker until --confirm-revisions; a /fail ping is sent), anything else the download or
# check stopped.
# Alpaca allows 200 requests/min per account. This uses 120/min, or 40/min while the engine is running.
# How to read the result and how the research harness uses the store: docs/ops/daily_bars.md
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
FORMER="${KAIBOT_FORMER_MEMBERS:-}"  # empty: the list comes from the membership itself (#847)

PY="$(command -v python3.13 || command -v python3.12 || command -v python3 || true)"
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)'; then
  echo "Needs Python 3.12+:  brew install python@3.13"; exit 1
fi
# Audit 2, 5.12 (#692): one download at a time. The night job and the engine (engine/fetch.py, when the Mac slept
# through the night job) both run this script; it re-runs itself under a lock on data/fetch_daily.lock, and a second
# run while one holds it says so and exits 0 (scripts/fetch_lock.py). --status and --check only read: no lock.
if [ -z "${1:-}" ] && [ -z "${KAIBOT_FETCH_LOCKED:-}" ]; then
  mkdir -p data
  KAIBOT_FETCH_LOCKED=1 exec "$PY" scripts/fetch_lock.py data/fetch_daily.lock -- /bin/bash "$PWD/scripts/fetch_daily.sh"
fi
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q --disable-pip-version-check --require-hashes -r requirements-engine.txt  # locked (uv.lock export, #122)
export SSL_CERT_FILE="${SSL_CERT_FILE:-$(.venv/bin/python -m certifi)}"  # macOS python.org builds lack root certs

ARGS=()
if [ -z "$FORMER" ]; then ARGS+=(--pit-universe); elif [ -f "$FORMER" ]; then ARGS+=(--symbols-file "$FORMER"); fi

case "${1:-}" in
  --status) exec .venv/bin/python scripts/fetch_daily.py --status ${ARGS[@]+"${ARGS[@]}"} ;;
  --check)  exec .venv/bin/python scripts/fetch_daily.py --check ;;
  --write-manifest) exec .venv/bin/python scripts/fetch_daily.py --write-manifest ;;
  --confirm-revisions) exec .venv/bin/python scripts/fetch_daily.py --confirm-revisions ;;
  "") ;;
  *) echo "Usage: ./scripts/fetch_daily.sh [--status|--check|--write-manifest|--confirm-revisions]"; exit 2 ;;
esac

[ -f "$ENV_FILE" ] || { echo "No .env found at $ENV_FILE (set KAIBOT_ENV_FILE=/path/to/.env)"; exit 1; }
grep -q "^ALPACA_API_KEY=" "$ENV_FILE" || { echo "Missing ALPACA_API_KEY in $ENV_FILE"; exit 1; }
grep -Eq "^(ALPACA_SECRET|ALPACA_API_SECRET)=" "$ENV_FILE" || { echo "Missing ALPACA_SECRET in $ENV_FILE"; exit 1; }
PER_MIN=120
if pgrep -f "kaibot.engine" >/dev/null 2>&1; then
  PER_MIN=40; echo "The engine is running: downloading slowly (40 requests/min) to leave it room."
fi
if [ -z "$FORMER" ]; then echo "Point-in-time S&P 500: every member outside the universe file, from the membership"
elif [ -f "$FORMER" ]; then echo "Former index members: $FORMER (KAIBOT_FORMER_MEMBERS)"
else echo "No $FORMER (KAIBOT_FORMER_MEMBERS): downloading today's universe only."; fi

awake() { if command -v caffeinate >/dev/null 2>&1; then caffeinate -is "$@"; else "$@"; fi; }
mkdir -p logs data
trap 'echo; echo "Stopped. Run again to resume."; exit 130' INT TERM
# Under the nightly job (scripts/service_run.sh) this script's output is already appended to logs/fetch_daily.log:
# then nothing is tee'd into it a second time (a plain tee would also truncate the job's earlier nights). A run by hand
# appends (#1494: a plain tee there erased the text of the engine's failed fetches earlier that day).
LOG=logs/fetch_daily.log
TO_LOG="$LOG"
[ "$LOG" -ef /dev/stdout ] && TO_LOG=/dev/null
frc=0
awake .venv/bin/python scripts/fetch_daily.py --env "$ENV_FILE" --per-min "$PER_MIN" --lock-held --incremental \
  ${ARGS[@]+"${ARGS[@]}"} \
  2>&1 | tee -a "$TO_LOG" || frc=$?
# #1526 (audit 6, D6-5): exit 4 = a mass vendor revision holds the store (no fetch-complete marker, so the live loader
# decides nothing on it). The alarm goes out once per hold as a /fail ping (scripts/fetch_alarms.py); the exit code
# makes an engine-run fetch end in daily_fetch_failed. Any other failure stops here, as before.
if [ "$frc" = 4 ]; then
  ALARM="$(.venv/bin/python scripts/fetch_alarms.py --data data --revisions-only 2>&1 | tail -n 1 || true)"
  echo "$ALARM"
  if [ "${ALARM#ALARM}" != "$ALARM" ] && [ -f scripts/healthcheck.py ]; then
    .venv/bin/python scripts/healthcheck.py --env-file "$ENV_FILE" fail "daily data: $ALARM" >/dev/null 2>&1 \
      || echo "The revision hold's ping could not be sent."
  fi
  exit 4
fi
[ "$frc" = 0 ] || exit "$frc"
echo "Checking (offline)…"
rc=0
.venv/bin/python scripts/fetch_daily.py --check 2>&1 | tee logs/fetch_daily_check.log || rc=$?
# The integrity summary goes into logs/fetch_daily.log too (on a nightly run it is already there through stdout).
SUMMARY=data/daily/check/integrity.txt
if [ "$TO_LOG" != /dev/null ] && [ -f "$SUMMARY" ]; then
  { echo "== integrity check $(date '+%Y-%m-%d %H:%M:%S %Z') (exit $rc)"; cat "$SUMMARY"; } >>"$LOG"
fi
case "$rc" in
  0) ;;
  3) echo "The daily store has a bar that fails a hard check inside the engine's 600-day window (see $SUMMARY and"
     echo "docs/ops/daily_bars.md). Older findings alone do not fail this run." ;;
  *) echo "The offline check stopped (exit $rc): see logs/fetch_daily_check.log." ;;
esac
# Audit 3, #843 (T-1): the point-in-time store check after every fetch (offline, seconds): does the store hold a key of
# every current S&P 500 member, as the live view will read it tonight? Its verdict goes into the log and, on FAIL,
# to the engine's Healthchecks check as a /fail ping (scripts/healthcheck.py; nothing is sent without its URL). It
# never changes this script's exit code: the engine's own guard (daily-data check universe_incomplete) blocks buys.
echo "Checking the point-in-time store (offline)…"
prc=0
.venv/bin/python scripts/check_pit_store.py --data data 2>&1 | tee logs/check_pit_store.log || prc=$?
VERDICT="$(tail -n 1 logs/check_pit_store.log 2>/dev/null || true)"
if [ "$TO_LOG" != /dev/null ]; then
  echo "== pit store check $(date '+%Y-%m-%d %H:%M:%S %Z') (exit $prc): $VERDICT" >>"$LOG"
fi
if [ "$prc" != 0 ] && [ -f scripts/healthcheck.py ]; then
  .venv/bin/python scripts/healthcheck.py --env-file "$ENV_FILE" fail "daily store: $VERDICT" >/dev/null 2>&1 \
    || echo "The pit store check failed and its ping could not be sent."
fi
# 23/5 overnight trading (7 Dec 2026): are tonight's daily bars still the regular session's (their high and low
# inside the session's SIP minute range)? A FAIL means Alpaca's daily bar may now include extended-hours or overnight
# prints: it goes to the log and to the engine's Healthchecks check as a /fail ping, and never changes this script's
# exit code (scripts/check_session_envelope.py, src/kaibot/ingest/session_envelope.py).
echo "Checking the session envelope of the last session's bars…"
erc=0
.venv/bin/python scripts/check_session_envelope.py --data data --env "$ENV_FILE" --per-min "$PER_MIN" 2>&1 \
  | tee logs/check_session_envelope.log || erc=$?
EVERDICT="$(tail -n 1 logs/check_session_envelope.log 2>/dev/null || true)"
if [ "$TO_LOG" != /dev/null ]; then
  echo "== session envelope check $(date '+%Y-%m-%d %H:%M:%S %Z') (exit $erc): $EVERDICT" >>"$LOG"
fi
if [ "$erc" = 1 ] && [ -f scripts/healthcheck.py ]; then
  .venv/bin/python scripts/healthcheck.py --env-file "$ENV_FILE" fail "daily bars: $EVERDICT" >/dev/null 2>&1 \
    || echo "The session envelope check failed and its ping could not be sent."
fi
# #1238 (audit 4, D4-4): the committed S&P 500 membership against an index fund's holdings file (one request, no
# key). Report only: the verdict (OK / WARN / UNREADABLE) goes into the log and never changes this script's exit code.
echo "Comparing the membership with the fund's holdings…"
.venv/bin/python scripts/fetch_index_holdings.py --data data 2>&1 | tee logs/index_holdings.log || true
HVERDICT="$(tail -n 1 logs/index_holdings.log 2>/dev/null || true)"
if [ "$TO_LOG" != /dev/null ]; then
  echo "== index holdings check $(date '+%Y-%m-%d %H:%M:%S %Z'): $HVERDICT" >>"$LOG"
fi
# #1237 (audit 4, D4-3): the last session's closes and volumes against a second free source (Massive grouped daily,
# one request). Report only: the verdict (OK / WARN / UNAVAILABLE) goes into the log, never into this exit code.
echo "Comparing the last session with a second source…"
.venv/bin/python scripts/fetch_crosscheck.py --data data --env "$ENV_FILE" 2>&1 | tee logs/second_source.log || true
SVERDICT="$(tail -n 1 logs/second_source.log 2>/dev/null || true)"
if [ "$TO_LOG" != /dev/null ]; then
  echo "== second source check $(date '+%Y-%m-%d %H:%M:%S %Z'): $SVERDICT" >>"$LOG"
fi
# #1526 (audit 6, D6-5): the two comparisons above are report only, but their WARN (or a source that has not answered
# on 3 nights in a row) is now an alarm: one /fail ping with the lines (scripts/fetch_alarms.py,
# src/kaibot/ingest/data_alarms.py; once per night, an engine re-run the same night sends nothing more). Never
# changes this script's exit code. #2051: a source's outage counts as said only when the ping was delivered
# (--confirm: not without an address, not after a failed send); until then the next night says it again.
ALARM="$(.venv/bin/python scripts/fetch_alarms.py --data data --second-source "$SVERDICT" --holdings "$HVERDICT" \
         2>&1 | tail -n 1 || true)"
if [ "$TO_LOG" != /dev/null ]; then
  echo "== data alarms $(date '+%Y-%m-%d %H:%M:%S %Z'): $ALARM" >>"$LOG"
fi
if [ "${ALARM#ALARM}" != "$ALARM" ] && [ -f scripts/healthcheck.py ]; then
  echo "$ALARM"
  if .venv/bin/python scripts/healthcheck.py --env-file "$ENV_FILE" --confirm fail "daily data: $ALARM" \
       >/dev/null 2>&1; then
    .venv/bin/python scripts/fetch_alarms.py --data data --delivered >/dev/null 2>&1 \
      || echo "The data alarm was sent but not recorded: an outage in it is said again tomorrow."
  else
    echo "The data alarm's ping could not be sent."
  fi
fi
# #1375: the held stocks' split-adjusted closes and 100-day average into kaibot.daily_close (migration 0076), for the
# stock sheet's chart. Reads only this store (up to its fetch-complete marker) and writes Supabase with the service
# key; no market-data request. Display only: never changes this script's exit code.
echo "Writing the held stocks' closes for the chart…"
.venv/bin/python scripts/fetch_daily_close.py --data data --env "$ENV_FILE" 2>&1 | tee logs/daily_close.log || true
CVERDICT="$(tail -n 1 logs/daily_close.log 2>/dev/null || true)"
if [ "$TO_LOG" != /dev/null ]; then
  echo "== daily closes $(date '+%Y-%m-%d %H:%M:%S %Z'): $CVERDICT" >>"$LOG"
fi
exit "$rc"
