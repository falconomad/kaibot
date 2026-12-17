#!/usr/bin/env bash
# Always-on engine on the Mac (issue #121): installs three launchd agents in ~/Library/LaunchAgents.
#   ./scripts/install_service.sh              install (Docker if Docker Desktop runs now, otherwise Python)
#   ./scripts/install_service.sh --docker | --python   choose the way, as with run_engine.sh
#   ./scripts/install_service.sh --dry-run --out DIR    write the plists to DIR only (no launchctl; works on Linux)
#   ./scripts/install_service.sh --only collect-alt     (re)install com.kaibot.collect-alt alone, and only when its
#                    plist is missing, differs or is not loaded; the engine and the daily job are not touched. The
#                    daily job runs it every night, so the watch arrives with a release and nobody installs it by hand
# com.kaibot.engine  starts at login and every weekday at 15:00 (Mac time); the engine itself waits for the
#                    broker's session. Restarted about a minute after a crash. Keeps the Mac awake (caffeinate).
# com.kaibot.daily   03:15 Tuesday-Saturday: rotate logs, back up local files, refresh the daily bar store; again
#                    at 07:45 (a catch-up: only the refresh, which skips what it has). Mac time (Europe/Berlin):
#                    03:15 is 21:15 New York (22:15 in the weeks the two clocks change on different dates), after
#                    Alpaca's daily bar is complete (20:15 ET), and 07:45 is still hours before the open (#206).
#                    Also at every login and boot (RunAtLoad): launchd skips calendar runs while the Mac is OFF (not
#                    asleep), so a Mac off at the weekend catches up Friday's bars when it starts on Monday. Running
#                    twice a day is harmless: the second run only refreshes, and the refresh skips what it has.
# com.kaibot.collect-alt  the new-listing watch (#376: scripts/collect_alt.py --source listings, a shadow collector the
#                    engine never reads; log logs/collect_alt.log): 00:45 and 08:15 every day, Mac time, and at login
#                    and boot (the Mac may be off at 00:45); it collects once per day (service_run.sh collect-alt).
# Logs: ~/Library/Logs/kaibot/. Remove with ./scripts/uninstall_service.sh. Runbook: docs/ops/always_on.md.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$PWD"
MODE=auto; DRY=0; OUT="$HOME/Library/LaunchAgents"; ONLY=""
while [ $# -gt 0 ]; do
  case "$1" in
    --docker) MODE=docker;; --python) MODE=python;;
    --dry-run) DRY=1;; --out) OUT="$2"; shift;;
    --only) ONLY="${2:-}"; shift; [ "$ONLY" = collect-alt ] || { echo "--only takes collect-alt"; exit 2; };;
    *) sed -n '2,12p' "$0"; exit 2;;
  esac; shift
done
# --only from the daily job: keep the mode the service was installed with (its plist sets KAIBOT_SERVICE_MODE)
if [ -n "$ONLY" ] && [ "$MODE" = auto ]; then
  case "${KAIBOT_SERVICE_MODE:-}" in docker|python) MODE="$KAIBOT_SERVICE_MODE";; esac
fi
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
LOG_DIR="$HOME/Library/Logs/kaibot"
# Mac local time. Audit 6 O6-11 (#1594): 15:00 Berlin was 09:00 New York most of the year but 10:00, inside the
# session, in the weeks the US has changed its clocks and Europe has not (mid to late March, around 1 November).
# 13:00 Berlin is 07:00 New York, 08:00 in those weeks: always before the 09:30 open.
ENGINE_HOUR="${KAIBOT_START_HOUR:-13}"

if [ "$DRY" = 0 ]; then
  [ "$(uname -s)" = Darwin ] || { echo "launchd is macOS only. On Linux use: docker compose up -d (docs/ops/run_engine.md)"; exit 1; }
  [ -f "$ENV_FILE" ] || { echo "No .env found at $ENV_FILE (set KAIBOT_ENV_FILE=/path/to/.env)"; exit 1; }
fi
if [ "$MODE" = auto ]; then
  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then MODE=docker; else MODE=python; fi
fi

xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }  # bash 3.2 and 5.2 alike
# launchd starts jobs with a bare PATH: keep today's, plus the usual places of docker, brew and python.org Python.
# Each folder once (#376): a reinstall from inside the service (its PATH is this one) writes the same plist again.
SVC_PATH="$(printf '%s' "$PATH:/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin" |
  awk -v RS=: '{ sub(/\n$/, "") } $0 != "" && !seen[$0]++ { printf "%s%s", (n++ ? ":" : ""), $0 }')"

env_block() {
  cat <<EOF
	<key>EnvironmentVariables</key>
	<dict>
		<key>PATH</key><string>$(xml "$SVC_PATH")</string>
		<key>HOME</key><string>$(xml "$HOME")</string>
		<key>KAIBOT_ENV_FILE</key><string>$(xml "$ENV_FILE")</string>
		<key>KAIBOT_LOG_DIR</key><string>$(xml "$LOG_DIR")</string>
		<key>KAIBOT_SERVICE_MODE</key><string>$MODE</string>
	</dict>
EOF
}

engine_plist() {
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- Kaibot engine (issue #121). Written by scripts/install_service.sh; edit that script, not this file. -->
<plist version="1.0">
<dict>
	<key>Label</key><string>com.kaibot.engine</string>
	<key>ProgramArguments</key>
	<array>
		<string>/bin/bash</string>
		<string>$(xml "$REPO/scripts/service_run.sh")</string>
		<string>engine</string>
	</array>
	<key>WorkingDirectory</key><string>$(xml "$REPO")</string>
$(env_block)
	<key>RunAtLoad</key><true/>
	<key>KeepAlive</key>
	<dict>
		<key>SuccessfulExit</key><false/>
	</dict>
	<key>ThrottleInterval</key><integer>60</integer>
	<key>StartCalendarInterval</key>
	<array>
$(for d in 1 2 3 4 5; do printf '\t\t<dict><key>Weekday</key><integer>%d</integer><key>Hour</key><integer>%d</integer><key>Minute</key><integer>0</integer></dict>\n' "$d" "$ENGINE_HOUR"; done)
	</array>
	<key>AbandonProcessGroup</key><true/>
	<key>ExitTimeOut</key><integer>90</integer>
	<key>ProcessType</key><string>Standard</string>
	<key>StandardOutPath</key><string>$(xml "$LOG_DIR/engine.log")</string>
	<key>StandardErrorPath</key><string>$(xml "$LOG_DIR/engine.log")</string>
</dict>
</plist>
EOF
}

daily_plist() {
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- Kaibot nightly job (issue #121). Written by scripts/install_service.sh; edit that script, not this file. -->
<plist version="1.0">
<dict>
	<key>Label</key><string>com.kaibot.daily</string>
	<key>ProgramArguments</key>
	<array>
		<string>/bin/bash</string>
		<string>$(xml "$REPO/scripts/service_run.sh")</string>
		<string>daily</string>
	</array>
	<key>WorkingDirectory</key><string>$(xml "$REPO")</string>
$(env_block)
	<key>RunAtLoad</key><true/>
	<key>StartCalendarInterval</key>
	<array>
$(for d in 2 3 4 5 6; do for hm in "3 15" "7 45"; do set -- $hm; printf '\t\t<dict><key>Weekday</key><integer>%d</integer><key>Hour</key><integer>%d</integer><key>Minute</key><integer>%d</integer></dict>\n' "$d" "$1" "$2"; done; done)
	</array>
	<key>LowPriorityIO</key><true/>
	<key>Nice</key><integer>5</integer>
	<key>ProcessType</key><string>Background</string>
	<key>StandardOutPath</key><string>$(xml "$LOG_DIR/daily.log")</string>
	<key>StandardErrorPath</key><string>$(xml "$LOG_DIR/daily.log")</string>
</dict>
</plist>
EOF
}

collect_alt_plist() {
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- Kaibot new-listing watch (issue #376). Written by scripts/install_service.sh; edit that script, not this file. -->
<plist version="1.0">
<dict>
	<key>Label</key><string>com.kaibot.collect-alt</string>
	<key>ProgramArguments</key>
	<array>
		<string>/bin/bash</string>
		<string>$(xml "$REPO/scripts/service_run.sh")</string>
		<string>collect-alt</string>
	</array>
	<key>WorkingDirectory</key><string>$(xml "$REPO")</string>
$(env_block)
	<key>RunAtLoad</key><true/>
	<key>StartCalendarInterval</key>
	<array>
		<dict><key>Hour</key><integer>0</integer><key>Minute</key><integer>45</integer></dict>
		<dict><key>Hour</key><integer>8</integer><key>Minute</key><integer>15</integer></dict>
	</array>
	<key>LowPriorityIO</key><true/>
	<key>Nice</key><integer>10</integer>
	<key>ProcessType</key><string>Background</string>
	<key>StandardOutPath</key><string>$(xml "$LOG_DIR/collect_alt.log")</string>
	<key>StandardErrorPath</key><string>$(xml "$LOG_DIR/collect_alt.log")</string>
</dict>
</plist>
EOF
}

if [ -n "$ONLY" ]; then  # #376: the watch alone; quiet when nothing changed (the daily job calls this every night)
  CA="${OUT:?}/com.kaibot.collect-alt.plist"
  new="$(collect_alt_plist)"
  if [ "$DRY" = 1 ]; then mkdir -p "$OUT"; printf '%s\n' "$new" > "$CA"; echo "Wrote $CA"; exit 0; fi
  DOMAIN="gui/$(id -u)"
  if [ -f "$CA" ] && [ "$(cat "$CA")" = "$new" ] && launchctl print "$DOMAIN/com.kaibot.collect-alt" >/dev/null 2>&1; then
    exit 0
  fi
  mkdir -p "$OUT" "$LOG_DIR"
  printf '%s\n' "$new" > "$CA.new"
  plutil -lint -s "$CA.new" || { echo "the new plist did not pass plutil -lint: nothing installed"; exit 1; }
  mv -f "$CA.new" "$CA"
  launchctl bootout "$DOMAIN/com.kaibot.collect-alt" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$CA"
  echo "Installed com.kaibot.collect-alt (the new-listing watch, #376): 00:45 and 08:15 Mac time and at login;" \
       "log $LOG_DIR/collect_alt.log"
  exit 0
fi

mkdir -p "$OUT"
engine_plist > "$OUT/com.kaibot.engine.plist"
daily_plist > "$OUT/com.kaibot.daily.plist"
collect_alt_plist > "$OUT/com.kaibot.collect-alt.plist"
if [ "$DRY" = 1 ]; then
  echo "Wrote $OUT/com.kaibot.engine.plist, $OUT/com.kaibot.daily.plist and $OUT/com.kaibot.collect-alt.plist (mode $MODE)."
  exit 0
fi

mkdir -p "$LOG_DIR"
chmod +x scripts/*.sh
for p in "$OUT/com.kaibot.engine.plist" "$OUT/com.kaibot.daily.plist" "$OUT/com.kaibot.collect-alt.plist"; do
  plutil -lint -s "$p"
done
if grep -q . <<<"$(./scripts/engine_guard.sh --list)"; then
  echo "Note: an engine started by hand is running. The service stands by and takes over within a minute of it"
  echo "stopping (no second engine). To switch now: stop it (Ctrl-C), the service starts right after."
fi
DOMAIN="gui/$(id -u)"
for label in com.kaibot.daily com.kaibot.collect-alt com.kaibot.engine; do
  launchctl bootout "$DOMAIN/$label" 2>/dev/null || true
  launchctl bootstrap "$DOMAIN" "$OUT/$label.plist"
done
grep -q '^HEALTHCHECKS_PING_URL=.' "$ENV_FILE" && ALARMS=on || ALARMS="off (no HEALTHCHECKS_PING_URL in $ENV_FILE)"
cat <<EOF
Installed (mode $MODE). The engine starts now and at every login, and every weekday at ${ENGINE_HOUR}:00.
The new-listing watch (com.kaibot.collect-alt, #376) collects once a day: 00:45 or 08:15, or at login.
  status:   ./scripts/service.sh status
  logs:     ./scripts/service.sh logs      ($LOG_DIR)
  stop:     ./scripts/service.sh stop      (for today; hold = until you say so)
  release:  $(bash scripts/release.sh --show | head -n1)
  alarms:   $ALARMS
For an unattended Mac mini: sudo pmset -a sleep 0 disksleep 0 autorestart 1 (never sleep, start after a power
failure); macOS updates "download only"; and either automatic login for this user (launch agents run only while you
are logged in) or FileVault, not both: docs/ops/always_on.md, "Restarts: updates and FileVault". Check: ./scripts/run_engine.sh --check
EOF
