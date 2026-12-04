#!/usr/bin/env bash
# Does the daily store hold the point-in-time keys the live daily path reads (#812)? Read-only: no network, no
# writes, no broker. Loads the view as the live daily path does and ends with
#   "OK: live path would trade N stocks"  or  "FAIL: live path would stop (no orders) — missing keys" (or why).
# Audit 3, E-1: members the store holds under a SYMBOL@ASOF key are not in N; the OK line ends with
#   "; M members not tradable yet: store key not mapped".
#   ./scripts/check_pit_store.sh            the store at $KAIBOT_DAILY_DATA (default data/)
#   ./scripts/check_pit_store.sh --json     the full report first
#   ./scripts/check_pit_store.sh --complete also fail unless every key is in the store (#844: "726 of 726 keys")
#   ./scripts/check_pit_store.sh --manifest also fail unless keys.csv lists every key of the store (#846)
# Every run prints the universe guard's line (#843): the counts the engine's buy guard takes; a refusal is a FAIL.
# Exit 0: OK; 1: FAIL.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -x .venv/bin/python ] || { echo "No .venv here: the first engine start builds it (or ./scripts/run_engine.sh --prepare while no engine runs)"; exit 1; }
exec .venv/bin/python scripts/check_pit_store.py "$@"
