#!/usr/bin/env bash
# The Mac's auto-release job (docs/ops/auto_release.md): one launchd agent, com.kaibot.auto-release, every 30 minutes.
#   ./scripts/install_auto_release.sh               install (or update) it, from the release this checkout runs
#   ./scripts/install_auto_release.sh --dry-run     what the installed job would do now: prints, changes nothing
#   ./scripts/install_auto_release.sh --status      installed? from which release? its last log lines
#   ./scripts/install_auto_release.sh --uninstall   stop it and remove it (the engine is not touched)
#   ./scripts/install_auto_release.sh --write-plist DIR   write the plist to DIR only (no copy, no launchctl; tests)
# Run it in the engine's checkout (~/Projects/kaibot, com.kaibot.engine's WorkingDirectory), on a pinned release.
# It copies scripts/auto_release.py, scripts/healthcheck.py and the NYSE calendar (src/kaibot/ingest/
# nyse_sessions.py) of the checked-out release into KAIBOT_AUTO_RELEASE_HOME (default ~/Library/Application
# Support/kaibot/auto-release): the job runs that copy, never the code of the checkout it moves. The copy updates
# itself from the release the engine runs steadily (auto_release.py refresh_install, also from the daily job: QA-Ops,
# 5 Dec 2026); this command again is needed only when the plist below changes. Turn it off: touch data/AUTO_RELEASE_OFF (or
# KAIBOT_AUTO_RELEASE=0 in the .env), or --uninstall. It never touches com.kaibot.engine's or com.kaibot.daily's
# plist, the research runner's checkout or the .env.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$(pwd -P)"
LABEL=com.kaibot.auto-release
ACTION=install; OUT="$HOME/Library/LaunchAgents"
case "${1:-}" in
  "") ;;
  --dry-run) ACTION=dry;; --status) ACTION=status;; --uninstall) ACTION=uninstall;;
  --write-plist) ACTION=plist; OUT="${2:?--write-plist needs a folder}";;
  *) sed -n '2,7p' "$0"; exit 2;;
esac
HOME_DIR="${KAIBOT_AUTO_RELEASE_HOME:-$HOME/Library/Application Support/kaibot/auto-release}"
ENV_FILE="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
LOG_DIR="${KAIBOT_LOG_DIR:-$HOME/Library/Logs/kaibot}"
RUNNER="${KAIBOT_RUNNER_CHECKOUT:-$HOME/Library/Kaibo/runner}"  # after the move (docs/ops/one_kaibo_folder.md)
[ -n "${KAIBOT_RUNNER_CHECKOUT:-}" ] || [ -d "$RUNNER" ] || RUNNER="$HOME/Projects/kaibot-runner"
INTERVAL="${KAIBOT_AUTO_RELEASE_EVERY_S:-1800}"
PLIST="$OUT/$LABEL.plist"
DOMAIN="gui/$(id -u)"
die() { echo "install_auto_release: $*" >&2; exit 1; }
xml() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

python_311() {  # the first Python 3.11+ (zoneinfo, the calendar's datetime.UTC), as a path that stays put
  local p real
  for p in python3.13 python3.12 python3.11 /opt/homebrew/bin/python3 /usr/local/bin/python3 python3 \
           "$REPO/.venv/bin/python"; do
    command -v "$p" >/dev/null 2>&1 || continue
    real="$("$p" -c 'import os, sys
assert sys.version_info >= (3, 11)
print(os.path.realpath(sys.executable))' 2>/dev/null)" || continue
    [ -x "$real" ] && { echo "$real"; return 0; }
  done
  return 1
}

plist() {  # plist PYTHON
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<!-- Kaibot auto-release (docs/ops/auto_release.md). Written by scripts/install_auto_release.sh; edit that, not this. -->
<plist version="1.0">
<dict>
	<key>Label</key><string>$LABEL</string>
	<key>ProgramArguments</key>
	<array>
		<string>$(xml "$1")</string>
		<string>$(xml "$HOME_DIR/auto_release.py")</string>
		<string>--repo</string>
		<string>$(xml "$REPO")</string>
	</array>
	<key>WorkingDirectory</key><string>$(xml "$REPO")</string>
	<key>EnvironmentVariables</key>
	<dict>
		<key>PATH</key><string>$(xml "$PATH:/opt/homebrew/bin:/usr/local/bin:/Applications/Docker.app/Contents/Resources/bin:/usr/bin:/bin:/usr/sbin:/sbin")</string>
		<key>HOME</key><string>$(xml "$HOME")</string>
		<key>KAIBOT_ENV_FILE</key><string>$(xml "$ENV_FILE")</string>
		<key>KAIBOT_LOG_DIR</key><string>$(xml "$LOG_DIR")</string>
		<key>KAIBOT_RUNNER_CHECKOUT</key><string>$(xml "$RUNNER")</string>
	</dict>
	<key>RunAtLoad</key><false/>
	<key>StartInterval</key><integer>$INTERVAL</integer>
	<key>ProcessType</key><string>Background</string>
	<key>StandardOutPath</key><string>$(xml "$LOG_DIR/auto_release.launchd.log")</string>
	<key>StandardErrorPath</key><string>$(xml "$LOG_DIR/auto_release.launchd.log")</string>
</dict>
</plist>
EOF
}

installed_python() {  # the interpreter the installed plist runs
  [ -f "$OUT/$LABEL.plist" ] || return 1
  /usr/bin/plutil -extract ProgramArguments.0 raw -o - "$OUT/$LABEL.plist" 2>/dev/null
}

case "$ACTION" in
  plist)
    PY="$(python_311 || echo /usr/bin/python3)"; mkdir -p "$OUT"; plist "$PY" > "$PLIST"
    echo "Wrote $PLIST (python $PY)."; exit 0 ;;
  dry)
    [ -f "$HOME_DIR/auto_release.py" ] || die "not installed: run ./scripts/install_auto_release.sh first"
    PY="$(installed_python || python_311)" || die "no Python 3.11+ found"
    exec env KAIBOT_ENV_FILE="$ENV_FILE" KAIBOT_LOG_DIR="$LOG_DIR" KAIBOT_RUNNER_CHECKOUT="$RUNNER" \
      "$PY" "$HOME_DIR/auto_release.py" --repo "$REPO" --dry-run ;;
  status)
    if launchctl print "$DOMAIN/$LABEL" >/dev/null 2>&1; then echo "$LABEL: loaded (every $INTERVAL s)"
    else echo "$LABEL: not installed"; fi
    [ -f "$HOME_DIR/SOURCE" ] && echo "installed from: $(cat "$HOME_DIR/SOURCE")"
    [ -f data/AUTO_RELEASE_OFF ] && echo "switch: OFF (data/AUTO_RELEASE_OFF)"
    [ -f data/auto_release/refused ] && { echo "refused releases:"; sed 's/^/  /' data/auto_release/refused; }
    echo "--- last lines of $LOG_DIR/auto_release.log"; tail -n 8 "$LOG_DIR/auto_release.log" 2>/dev/null || true
    exit 0 ;;
  uninstall)
    launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
    rm -f "$PLIST"
    echo "Removed $LABEL. The engine, its pin and $HOME_DIR are left as they are (remove the folder by hand if you like)."
    exit 0 ;;
esac

# ---- install
[ "$(uname -s)" = Darwin ] || die "launchd is macOS only"
ENGINE_PLIST="$HOME/Library/LaunchAgents/com.kaibot.engine.plist"
[ -f "$ENGINE_PLIST" ] || die "the engine service is not installed: ./scripts/install_service.sh first"
WD="$(/usr/bin/plutil -extract WorkingDirectory raw -o - "$ENGINE_PLIST" 2>/dev/null || true)"
[ -n "$WD" ] && [ "$WD" -ef "$REPO" ] || die "run this in the engine's checkout ($WD), not in $REPO"
if [ -e "$RUNNER" ]; then
  case "$(cd "$RUNNER" && pwd -P)/" in "$REPO"/*) die "the research runner's checkout is inside the engine's";; esac
  case "$REPO/" in "$(cd "$RUNNER" && pwd -P)"/*) die "this checkout is the research runner's, or inside it";; esac
fi
PIN="$(head -n1 data/RELEASE 2>/dev/null | tr -d '[:space:]')"
case "$PIN" in rel-[0-9]*) ;; *) die "nothing is pinned (data/RELEASE: '${PIN:-none}'): pin a release first, ./scripts/release.sh --latest";; esac
WHY="$(bash scripts/release.sh --verify "$PIN" 2>&1)" || die "the pinned $PIN is not a release: $WHY"
[ "$(git rev-parse HEAD)" = "$(git rev-parse "refs/tags/$PIN^{commit}")" ] ||
  die "the checkout is not at the pinned $PIN: restart the engine first (./scripts/service.sh restart, outside 09:30-16:00 New York)"
git diff --quiet && git diff --cached --quiet || die "local changes in $REPO: the job is installed only from a clean release"
for f in scripts/auto_release.py scripts/healthcheck.py src/kaibot/ingest/nyse_sessions.py; do
  [ -f "$f" ] || die "$f is missing: this release is older than the auto-release job"
done
PY="$(python_311)" || die "no Python 3.11+ found: brew install python@3.13"

mkdir -p "$HOME_DIR" "$LOG_DIR" "$OUT"
for f in scripts/auto_release.py scripts/healthcheck.py src/kaibot/ingest/nyse_sessions.py; do
  cp "$f" "$HOME_DIR/$(basename "$f").tmp" && mv -f "$HOME_DIR/$(basename "$f").tmp" "$HOME_DIR/$(basename "$f")"
done
echo "$PIN $(git rev-parse HEAD) $(date -u +%FT%TZ)" > "$HOME_DIR/SOURCE"
plist "$PY" > "$PLIST"
plutil -lint -s "$PLIST"
launchctl bootout "$DOMAIN/$LABEL" 2>/dev/null || true
launchctl bootstrap "$DOMAIN" "$PLIST"
mkdir -p data
echo "$(date -u +%FT%TZ) auto-release: installed from $PIN ($(git rev-parse --short HEAD)) by $(id -un)" >> data/release_history.log
echo "Installed $LABEL from $PIN: every $((INTERVAL / 60)) minutes, it acts only on a weekday 16:30-21:00 New York or at a weekend."
echo "Check it now (prints the plan, changes nothing):  ./scripts/install_auto_release.sh --dry-run"
echo "Turn it off:  touch data/AUTO_RELEASE_OFF   (on again: rm data/AUTO_RELEASE_OFF), or --uninstall"
