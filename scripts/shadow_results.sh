#!/usr/bin/env bash
# S97 (#371): the shadow rules' results to date, from Supabase, read-only. Runs the four SELECTs of
# scripts/shadow_results.sql (docs/research/event_driven/design.md, section 5) in a session the SERVER keeps read-only
# (default_transaction_read_only=on, as a startup option and again as the first statement, for a pooler that drops
# startup options): a write would be refused, and the file has none. QA-Ops: the whole run is also ONE read-only
# transaction (psql -1, `set transaction read only` first), so a transaction-mode pooler (Supabase port 6543), which
# may run each statement on another backend and drops session settings, still cannot write.
#   PGSERVICE=kaibot-prod ./scripts/shadow_results.sh
# The connection is a libpq service (~/.pg_service.conf) with the password in ~/.pgpass, mode 600
# (docs/ops/secrets.md, "The database password"). #842 (audit 3 O-13): no connection string and no password on a
# command line. Until #842 this ran `psql "$DATABASE_URL"`, and a process list showed the whole string, password
# included, to every process of this user while psql ran. DATABASE_URL is not read any more; PGPASSWORD is dropped.
# Prints the four outputs in order (Q1, Q2, Q3, Q4), as psql aligned tables, ready to paste into #371 unchanged.
# Needs psql (brew install libpq). Exit 2 without PGSERVICE; psql's own code otherwise.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -z "${PGSERVICE:-}" ]; then
  echo "Set PGSERVICE to the libpq service of the Supabase database (docs/ops/secrets.md, 'The database password')."
  [ -z "${DATABASE_URL:-}" ] || echo "DATABASE_URL is not used any more (#842): it put the password on psql's command line."
  exit 2
fi
case "$PGSERVICE" in *[!A-Za-z0-9_.-]*) echo "PGSERVICE must be a service name, not a connection string"; exit 2 ;; esac
command -v psql >/dev/null || { echo "Needs psql: brew install libpq (then add its bin to PATH)"; exit 2; }
unset DATABASE_URL PGPASSWORD
PGOPTIONS="-c default_transaction_read_only=on -c statement_timeout=60s" \
  exec psql -X -1 -v ON_ERROR_STOP=1 -P pager=off \
  -c "set transaction read only" -c "set default_transaction_read_only = on" -f scripts/shadow_results.sql
