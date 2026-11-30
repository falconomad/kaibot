#!/usr/bin/env bash
# Alpha Vantage EARNINGS backfill, free tier only, research only (decision 20, issue #797; docs/ops/alphavantage.md).
#   ./scripts/fetch_av_earnings.sh                  one daily batch: the upcoming-earnings calendar (1 request, display
#                                                   only), then at most 19 EARNINGS requests, 13 s apart (~5 minutes)
#   ./scripts/fetch_av_earnings.sh --status         progress and today's request count (offline)
#   ./scripts/fetch_av_earnings.sh --check-key      is ALPHAVANTAGE_API_KEY configured? (never shows it)
#   ./scripts/fetch_av_earnings.sh --install-daily  (since #891) removes the old separate launchd agent
#                                                   com.kaibot.av-earnings: the service's daily job runs the batch
#                                                   (--remove-old-agent: the same; the daily job calls it each night)
# Key: ALPHAVANTAGE_API_KEY in ~/Projects/kaibot-secrets/data.env. No key: a warning, exit 0.
# Audit 3 O-9 (#891): the nightly run is a step of `scripts/service_run.sh daily` (the service's PATH, its log
# logs/av_earnings.log, and the daily job's Healthchecks ping: /fail when this exits non-zero). This script installs
# nothing: it runs on the checkout's .venv as it is (the engine's start and the daily bar refresh make it), and a
# missing .venv is a failure that says so, never a pip install beside a running engine.
set -euo pipefail
cd "$(dirname "$0")/.."
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"

OLD_AGENT="$HOME/Library/LaunchAgents/com.kaibot.av-earnings.plist"
remove_old_agent() {  # #891: the third agent is gone; the daily job runs the batch
  [ -f "$OLD_AGENT" ] || return 0
  launchctl bootout "gui/$(id -u)/com.kaibot.av-earnings" 2>/dev/null || launchctl unload "$OLD_AGENT" 2>/dev/null || true
  rm -f "$OLD_AGENT" && echo "removed the old launchd agent com.kaibot.av-earnings (the service's daily job runs the batch now)"
}
if [ "${1:-}" = --install-daily ] || [ "${1:-}" = --remove-old-agent ]; then
  remove_old_agent
  echo "The Alpha Vantage batch runs in the service's daily job (scripts/service_run.sh daily; log logs/av_earnings.log)."
  exit 0
fi
if [ ! -x .venv/bin/python ]; then
  echo "FAILED: no .venv in $PWD (the engine's start or ./scripts/fetch_daily.sh makes it); nothing is installed here (#891)"
  exit 1
fi
export SSL_CERT_FILE="${SSL_CERT_FILE:-$(.venv/bin/python -m certifi)}"  # macOS python.org builds lack root certs
mkdir -p logs data/earnings/alphavantage

case "${1:-}" in
  --status|--check-key) exec .venv/bin/python scripts/fetch_av_earnings.py --env "$ENV_FILE" "$1" ;;
  "") ;;
  *) echo "Usage: ./scripts/fetch_av_earnings.sh [--status|--check-key|--install-daily]"; exit 2 ;;
esac
exec .venv/bin/python scripts/fetch_av_earnings.py --env "$ENV_FILE"
