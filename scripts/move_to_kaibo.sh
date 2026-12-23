#!/usr/bin/env bash
# One folder called kaibo on the Mac (docs/ops/one_kaibo_folder.md). Run it by hand, market closed.
#   ./scripts/move_to_kaibo.sh            only looks: what it would do and every reason not to (--check is the same)
#   ./scripts/move_to_kaibo.sh --go       moves; puts everything back by itself when a step fails or is interrupted
#   ./scripts/move_to_kaibo.sh --undo     moves back, also days later
# ~/Projects/kaibo-phone becomes ~/Projects/kaibo; ~/Projects/kaibot (the engine) becomes ~/Library/Kaibo/engine and
# ~/Projects/kaibot-runner, when it is there, ~/Library/Kaibo/runner. A research runner that is a user of its own
# (#837) stays in that user's home; only its links and its job are pointed at the new folder. kaibot-secrets,
# kaibot-backups and the logs stay where they are. The engine's settings file is read only to find a setting that is a
# path into a folder that moves: its name is said, never a value.
# Cut off (power, a closed lid)? Run the same command again: it goes on where it was. Between "stop" and "start" no
# kaibo job is loaded or could be loaded by a restart of the Mac, so there is never a second engine.
# Window closed? It goes back by itself, without the password when that ended with the window: then the engine is back
# and the research runner's job waits for one more --undo.
# Exit: 0 done; 1 failed, everything is back as it was; 2 refused, nothing was changed; 3 look now: not all is back.
# bash 3.2 (macOS). The GitHub repository is renamed by hand, not here.
set -uo pipefail

main() {
ACTION="${1:---check}"
case "$ACTION" in --check|--go|--undo) ;; *) sed -n '2,5p' "$0"; exit 2 ;; esac
[ -n "${HOME:-}" ] && [ -d "$HOME" ] || { echo "Refused: no home folder"; exit 2; }
HERE="$(cd "$(dirname "$0")" && pwd -P)"
cd / || exit 2  # started inside a folder that moves, nothing of this script may count as work in it
P="$HOME/Projects"; K="$HOME/Library/Kaibo"; ST="$K/.move"; LA="$HOME/Library/LaunchAgents"
E0="$P/kaibot"; E1="$K/engine"; R0="$P/kaibot-runner"; R1="$K/runner"; F0="$P/kaibo-phone"; F1="$P/kaibo"
DP="${KAIBO_DAEMON_DIR:-/Library/LaunchDaemons}/com.kaibot.research-runner.plist"
GUI="gui/$(id -u)"; ENGINE_JOB=com.kaibot.engine; RUNNER_JOB=com.kaibot.research-runner
HEALTH_MIN="${KAIBO_MOVE_HEALTH_MIN:-15}"; SETTLE_S="${KAIBO_MOVE_SETTLE_S:-60}"; POLL_S="${KAIBO_MOVE_POLL_S:-10}"
STOP_S=120  # an engine that was told to stop gets this long; service.sh waits 90
export PYTHONDONTWRITEBYTECODE=1
PY=""; LABELS=""; DUSER=""; MOVES=""; PHONE_REF=""; QUIET=0; SU=sudo; phase=""
load_plan
read_phase
case "$ACTION" in
  --check) check; exit $? ;;
  --go) go ;;
  --undo) undo_by_hand ;;
esac
}

say() { [ "$QUIET" = 1 ] || echo "$*"; [ ! -d "$ST" ] || echo "$(date '+%F %T') $*" >> "$ST/move.log"; }
refuse() { say "Refused: $*"; exit 2; }
help_py() { "$PY" "$HERE/move_to_kaibo_help.py" "$@"; }
has() { case " $MOVES " in *" $1 "*) return 0 ;; esac; return 1; }
clone() { [ -e "$1/.git" ]; }  # one of our folders, not something else that was put in its place
there() { [ -e "$1" ] || [ -L "$1" ]; }
at() { if clone "$2"; then echo "$2"; else echo "$1"; fi; }  # at OLD NEW: where the folder is now
cut_here() {  # tests: the power fails here, or the window is closed here
  case "${KAIBO_MOVE_CUT:-}" in "$1") kill -9 $$ ;; "$1:hup") kill -HUP $$ ;; esac
}
set_phase() { phase="$1"; echo "$1" | help_py put "$ST/phase"; }  # on the disk before it goes on

intact() {  # every folder and every job file is in its first place
  local l
  clone "$E0" && clone "$F0" && ! there "$E1" && ! there "$F1" && [ ! -e "$ST/venv-old" ] || return 1
  if has runner; then clone "$R0" && ! there "$R1" || return 1; fi
  for l in $LABELS; do [ -f "$LA/$l.plist" ] || return 1; done
  [ -z "$DUSER" ] || { [ -f "$DP" ] && [ ! -f "$DP.kaibo-original" ]; }
}
read_phase() {  # empty or damaged (a power cut) with a plan there: judged by what is on the disk
  phase="$(cat "$ST/phase" 2>/dev/null || true)"
  case "$phase" in going|undoing|moved|undone) return 0 ;; esac
  phase=""
  [ -n "$LABELS" ] && ! intact || return 0
  echo "The note of how far the move was is lost; the folders say that it was under way. --go finishes it, --undo goes back."
  phase=going
}

load_plan() {  # what the first run found; else the Python the engine's .venv was made with
  local k v
  if [ -f "$ST/plan" ]; then
    while IFS='=' read -r k v; do
      case "$k" in PY) PY="$v" ;; LABELS) LABELS="$v" ;; DUSER) DUSER="$v" ;; MOVES) MOVES="$v" ;; PHONE_REF) PHONE_REF="$v" ;; esac
    done < "$ST/plan"
  fi
  [ -n "$PY" ] && [ -x "$PY" ] && return 0
  PY="$("$(at "$E0" "$E1")/.venv/bin/python" -c 'import os, sys; print(os.path.abspath(sys._base_executable))' 2>/dev/null || true)"
  [ -n "$PY" ] || PY="$(command -v python3.13 || command -v python3.12 || command -v python3 || true)"
  "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || { echo "Refused: no Python 3.11 or newer found"; exit 2; }
}

check() {
  local text rc=0
  case "$phase" in
    moved) echo "The move is done. Back: bash $ST/bin/move_to_kaibo.sh --undo"; return 0 ;;
    going) echo "A move was cut off. Finish it: bash $ST/bin/move_to_kaibo.sh --go"; return 2 ;;
    undoing) echo "Going back was cut off. Finish it: bash $ST/bin/move_to_kaibo.sh --undo"; return 2 ;;
  esac
  text="$(help_py check)" || rc=$?
  echo "What --go would do:"; printf '%s\n' "$text" | sed -n 's/^WILL /  - /p'
  printf '%s\n' "$text" | sed -n 's/^NOTE /  note: /p'
  if [ "$rc" = 0 ]; then echo "Nothing speaks against it now. Nothing was changed."; return 0; fi
  echo "Reasons not to do it now:"
  printf '%s\n' "$text" | grep -v -E '^(WILL|NOTE|PLAN) ' | sed 's/^REFUSE /  - /'
  echo "Nothing was changed."
  return 2
}

enter() {  # one copy of this script, before anything is written. The lock ends with the process: none is ever left over
  local was="$phase"
  [ "$(uname -s)" = Darwin ] || refuse "this is for the Mac"
  mkdir -p "$ST/bin" "$ST/plists" && chmod 755 "$K" && chmod 700 "$ST" && exec 9>>"$ST/lock" || refuse "cannot write $ST"
  "$PY" -c 'import fcntl; fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)' 2>/dev/null ||
    { echo "Refused: this script is running already"; exit 2; }
  load_plan; read_phase >/dev/null
  [ "$phase" = "$was" ] || refuse "another copy of this script was at work just now; run it again"
}

begin() {  # awake until the end, also when the window is closed; the password once when the runner is a user of its own
  if command -v caffeinate >/dev/null 2>&1; then (trap '' HUP; exec caffeinate -i -s -w $$) 9>&- >/dev/null 2>&1 & fi
  if [ -n "$DUSER" ]; then
    say "The research runner is a user of its own ($DUSER): the Mac may ask for your password."
    sudo -v || refuse "no administrator password"
    (while kill -0 $$ 2>/dev/null; do sudo -n -v; sleep 50; done) 9>&- >/dev/null 2>&1 &
  fi
}

go() {
  local text f nyse
  if [ "$phase" = undoing ]; then echo "Going back was cut off: finishing that."; undo_by_hand; fi
  if [ "$phase" = moved ]; then echo "The move is done already."; exit 0; fi
  if [ "$phase" != going ]; then check || exit 2; fi
  enter
  if [ "$phase" != going ]; then
    text="$(help_py check)" || refuse "something changed just now; run it again"
    [ ! -e "$ST/venv-old" ] || refuse "$ST/venv-old is there from an earlier move"
    rm -f "${ST:?}/venv-made" "${ST:?}/acl" "${ST:?}/stop-asked" "${ST:?}/unproven"
    nyse="$HERE/../src/kaibot/ingest/nyse_sessions.py"; [ -f "$nyse" ] || nyse="$HERE/nyse_sessions.py"
    for f in "$HERE/move_to_kaibo.sh" "$HERE/move_to_kaibo_help.py" "$HERE/auto_release.py" "$nyse"; do
      [ "$(dirname "$f")" -ef "$ST/bin" ] || cp "$f" "$ST/bin/" || refuse "cannot copy $f"
    done
    { echo "PY=$PY"; printf '%s\n' "$text" | sed -n 's/^PLAN //p'; } | help_py put "$ST/plan" || refuse "cannot write $ST"
    load_plan
    for f in $LABELS; do cp -p "$LA/$f.plist" "$ST/plists/" || refuse "cannot copy $f.plist"; done
    sync
    begin
  else
    begin
    say "Going on with the move that was cut off."
    [ -z "$(engines)" ] || text="$(help_py window)" || refuse "$text"
  fi
  HERE="$ST/bin"
  trap 'fail "it was interrupted"' INT TERM
  trap 'window_closed' HUP PIPE
  set_phase going || refuse "cannot write $ST"
  cut_here plan
  forward
}

engines() { bash "$(at "$E0" "$E1")/scripts/engine_guard.sh" --list; }  # "" when none runs on this Mac

window_closed() {  # nobody reads the screen or can type a password now: the log only, and sudo never asks
  trap '' INT TERM HUP PIPE
  QUIET=1; SU="sudo -n"
  exec </dev/null >>"$ST/move.log" 2>&1
  fail "the window was closed"
}

fail() {
  trap '' INT TERM HUP PIPE
  say "STOPPED: $*"
  say "Putting everything back."
  undo; exit $?
}

forward() {
  local text
  say "1/7 stopping kaibo's jobs"; stop_all || fail "a job did not stop"
  cut_here stopped
  say "2/7 renaming the folders"
  help_py rename "$E0" "$E1" || fail "the engine's folder"
  cut_here engine
  if has runner; then help_py rename "$R0" "$R1" || fail "the runner's folder"; fi
  cut_here runner
  help_py rename "$F0" "$F1" || fail "the phone folder"
  cut_here phone
  say "3/7 the links of the research runner"
  relink "$E0=$E1" "$R0=$R1" || fail "the runner's links"
  cut_here links
  say "4/7 making the engine's Python environment anew (some minutes)"
  new_venv || fail "the new .venv"
  cut_here venv
  daemon_there || fail "the research runner's user cannot work with the new folder"
  say "5/7 starting the engine from $E1"
  install_plist "$ENGINE_JOB" || fail "the engine's job"
  cut_here plist
  start_engine "$E1" || fail "the engine did not start healthy"
  cut_here healthy
  say "6/7 the other jobs"
  others new && daemon_on new || fail "a job could not be started"
  cut_here others
  jobs_there || fail "the jobs are not those of the plan"
  text="$(help_py stale "$E0" "$R0" "$F0")" || fail "$text"
  set_phase moved || fail "cannot write $ST"
  trap - INT TERM HUP PIPE
  say "7/7 the phone folder"; phone_to_main 9>&-
  say "Done. The one folder is $F1. The engine runs from $E1 on $(head -n1 "$E1/data/RELEASE")."
  say "Next: docs/ops/one_kaibo_folder.md, 'Afterwards'. Back: bash $ST/bin/move_to_kaibo.sh --undo"
  exit 0
}

undo_by_hand() {
  local w
  case "$phase" in undoing|going|moved) ;; *) echo "Nothing to undo."; exit 2 ;; esac
  enter
  if [ "$phase" = moved ] || [ -n "$(engines)" ]; then  # an engine runs: every reason not to, before it is touched
    w="$(blocked all)" || refuse "$w"
    w="$(help_py window)" || refuse "$w"
    w="$(help_py busy "$(at "$E0" "$E1")" $LABELS)" || refuse "$w"
  fi
  begin
  HERE="$ST/bin"
  undo; exit $?
}

blocked() {  # blocked engine|all: why a folder cannot go back; engine: only what would keep the engine down
  local new old l bad=0 k names=engine
  [ "$1" = engine ] || names="engine phone"
  if [ "$1" = all ] && has runner; then names="$names runner"; fi
  for k in $names; do
    case "$k" in engine) new="$E1"; old="$E0" ;; phone) new="$F1"; old="$F0" ;; *) new="$R1"; old="$R0" ;; esac
    if clone "$new"; then
      ! there "$old" || { echo "$old is in the way of $new: move it elsewhere, then run this again"; bad=1; }
    else clone "$old" || { echo "neither $new nor $old is there"; bad=1; }; fi
  done
  [ "$1" = all ] || return "$bad"
  [ ! -f "$ST/venv-made" ] || [ -d "$ST/venv-old" ] || { echo "the first .venv is gone ($ST/venv-old)"; bad=1; }
  for l in $LABELS; do [ -f "$ST/plists/$l.plist" ] || { echo "the first job file is gone ($ST/plists/$l.plist)"; bad=1; }; done
  help_py stale "$E1" "$R1" "$F1" || bad=1
  return "$bad"
}
back() {  # back NEW OLD: only our folder goes back; an empty folder that was put in its place gives way
  if ! clone "$1"; then clone "$2" || { say "neither $1 nor $2 is there"; return 1; }; return 0; fi
  rmdir "$2" 2>/dev/null
  help_py rename "$1" "$2"
}

undo() {  # every step may be repeated; it looks at what is there, not at what was planned
  local bad=0 rest=0 w  # rest: not the engine, so the engine starts all the same
  trap '' INT TERM HUP PIPE
  ! clone "$E1" || rmdir "$E0" 2>/dev/null
  if ! w="$(blocked engine)"; then
    say "LOOK NOW: $w"
    say "Nothing was put back. Running engines: $(engines | tr '\n' ' ')(none: it is stopped). Then: bash $ST/bin/move_to_kaibo.sh --undo"
    return 3
  fi
  set_phase undoing || say "note: cannot write $ST/phase"
  if ! clone "$E0" || [ -e "$ST/venv-old" ]; then  # in its first place, an engine that still runs is left alone
    if ! stop_all; then
      say "LOOK NOW: a job did not stop, so no folder was moved back. Then: bash $ST/bin/move_to_kaibo.sh --undo"; return 3
    fi
    cut_here u-stopped
    if [ -d "$ST/venv-old" ]; then drop_new_venv && help_py rename "$ST/venv-old" "$(at "$E0" "$E1")/.venv" || bad=1; fi
    cut_here u-venv
    back "$E1" "$E0" || bad=1
    cut_here u-engine
  fi
  back "$F1" "$F0" || rest=1
  if has runner; then
    ! clone "$R1" || unload "$GUI/$RUNNER_JOB" || rest=1
    back "$R1" "$R0" || rest=1
  fi
  cut_here u-folders
  relink "$E1=$E0" "$R1=$R0" || rest=1
  if [ -f "$ST/acl" ]; then chmod -a "user:$DUSER allow search" "$HOME/Library" 2>/dev/null; rm -f "${ST:?}/acl"; fi
  if [ -n "$PHONE_REF" ] && [ "$PHONE_REF" != HEAD ] && ! clone "$F1"; then
    git -C "$F0" checkout -q "$PHONE_REF" 9>&- || say "note: $F0 is not on $PHONE_REF"
  fi
  if [ "$bad" = 1 ]; then
    say "LOOK NOW: the engine's folder is not back (above). No job was started. Then: bash $ST/bin/move_to_kaibo.sh --undo"; return 3
  fi
  cp -p "$ST/plists/$ENGINE_JOB.plist" "$LA/" || bad=1
  cut_here u-plist
  if running "$GUI/$ENGINE_JOB" && [ ! -e "$ST/stop-asked" ] && [ ! -e "$ST/unproven" ]; then
    say "the engine still runs from $E0"
  else stopped_as_asked; unload "$GUI/$ENGINE_JOB" && start_engine "$E0" || bad=1; fi
  others old || bad=1
  daemon_on old || { say "the research runner's job is not back"; rest=1; }
  jobs_there || rest=1
  if [ "$bad" = 1 ]; then
    say "LOOK NOW: the engine's folder is back, but not all is well (above): $E0/scripts/service.sh status"
    say "Then: bash $ST/bin/move_to_kaibo.sh --undo"; return 3
  fi
  if [ "$rest" = 1 ]; then
    say "LOOK NOW: the engine runs from $E0 as before, but not everything is back (above)."
    say "Run once more, market closed: bash $ST/bin/move_to_kaibo.sh --undo"; return 3
  fi
  set_phase undone
  say "Everything is back as it was, and the engine runs from $E0."
  [ "$ACTION" = --undo ] || return 1
}

# ------------------------------------------------------------------------------------------------ the jobs
loaded() { launchctl print "$1" >/dev/null 2>&1; }
running() { grep -q 'state = running' <<<"$(launchctl print "$1" 2>/dev/null)"; }
unload() {  # unload TARGET [sudo]: gone from launchd, and seen to be gone
  local n=0
  loaded "$1" || return 0
  ${2:-} launchctl bootout "$1" >/dev/null 2>&1
  while loaded "$1"; do n=$((n + 1)); [ "$n" -lt 100 ] || { say "$1 is still loaded"; return 1; }; sleep 1; done
}
load() {  # load DOMAIN PLIST [sudo]
  local n=0 t; t="$1/$(basename "$2" .plist)"
  until loaded "$t"; do
    n=$((n + 1)); [ "$n" -le 5 ] || { say "launchd did not take $2"; return 1; }
    [ "$n" = 1 ] || sleep 2  # bootstrap can fail for a moment right after a bootout
    ${3:-} launchctl bootstrap "$1" "$2" >/dev/null 2>&1
  done
}
off_list() {  # its plist out of launchd's folder; the first copy is in $ST/plists
  [ ! -f "$ST/plists/$1.plist" ] || rm -f "${LA:?}/${1:?}.plist"
}

stop_daemon() {  # the job of the runner's own user
  [ -n "$DUSER" ] || return 0
  unload "system/$RUNNER_JOB" "$SU" || return 1
  if [ -f "$DP" ] && [ ! -f "$DP.kaibo-original" ]; then $SU mv "$DP" "$DP.kaibo-original" || return 1; fi
  if [ -f "$DP" ]; then $SU mv -f "$DP" "$DP.kaibo-new" || return 1; fi  # launchd reads *.plist only
}

stop_all() {  # the engine last; afterwards nothing of kaibo is loaded, or found by launchd at a restart of the Mac
  local l e p n
  e="$(at "$E0" "$E1")"
  for l in com.kaibot.auto-release $LABELS; do
    [ "$l" != "$ENGINE_JOB" ] || continue
    unload "$GUI/$l" && off_list "$l" || return 1
  done
  stop_daemon || [ "$phase" = undoing ] || return 1  # going back, the engine does not wait for it (daemon_on says so)
  if running "$GUI/$ENGINE_JOB"; then echo 1 | help_py put "$ST/stop-asked" && (cd "$e" && bash scripts/service.sh stop) || return 1; fi
  cut_here half-stopped
  unload "$GUI/$ENGINE_JOB" && off_list "$ENGINE_JOB" || return 1
  p="$(cat "$e/data/live/watchdog.pid" 2>/dev/null || true)"; n=0
  while [ -n "$p" ] && grep -q kaibot.engine.watchdog <<<"$(ps -p "$p" -o command= 2>/dev/null)"; do
    [ "$n" != 0 ] || kill "$p" 2>/dev/null
    n=$((n + 1)); [ "$n" -lt 40 ] || { say "the watchdog (pid $p) did not stop"; return 1; }
    sleep 1
  done
  p="$(engines)"
  [ -z "$p" ] || { say "an engine is still running: $p"; return 1; }
  [ "$phase" = going ] || return 0  # going back never waits for them
  for n in 1 2 3 4 5 6; do  # the engine's helpers need a moment to end
    p="$(help_py strays "$E0" "$E1" "$R0" "$R1" "$F0" "$F1")" && return 0
    sleep "${KAIBO_MOVE_POLL_S:-5}"
  done
  say "$p"; return 1
}

stopped_as_asked() {  # the stop was cut off: launchd says "running" until the engine is out, and does not start it again
  local n=0
  [ -e "$ST/stop-asked" ] || return 0
  say "the engine was told to stop: waiting until it has, then it is started again"
  while running "$GUI/$ENGINE_JOB" || [ -n "$(engines)" ]; do
    n=$((n + 1)); [ "$n" -lt "$STOP_S" ] || { say "it still runs after $STOP_S s: launchd ends it"; return 0; }
    sleep 1
  done
}

folders() { help_py plist "$1" "$2" "$E0=$E1" "$R0=$R1" "$F0=$F1"; }
install_plist() {  # install_plist LABEL: its first plist with the new folders
  folders "$ST/plists/$1.plist" "$LA/$1.plist" || return 1
  ! command -v plutil >/dev/null 2>&1 || plutil -lint -s "$LA/$1.plist"
}

start_engine() {  # start_engine FOLDER: load it, then wait for a new heartbeat that holds for a minute
  local log off since end good=0 rc text
  log="$(help_py value "$ST/plists/$ENGINE_JOB.plist" EnvironmentVariables.KAIBOT_LOG_DIR)/engine.log"
  [ -z "$(engines)" ] || { say "an engine runs already"; return 1; }
  # until it is seen healthy, "running" proves nothing: a later --undo starts it again and waits for its heartbeat
  echo 1 | help_py put "$ST/unproven" || say "note: cannot write $ST/unproven"  # never a reason to leave it stopped
  rm -f "${ST:?}/stop-asked"  # none runs, and the one that starts now was not told to stop
  off="$(wc -c < "$log" 2>/dev/null | tr -d ' ')"; since="$(date +%s)"
  load "$GUI" "$LA/$ENGINE_JOB.plist" || return 1
  (cd "$1" && bash scripts/service.sh start) >/dev/null 2>&1  # clears the planned stop; a running engine stays
  cut_here started
  end=$((since + HEALTH_MIN * 60))
  while :; do
    rc=0; text="$(help_py healthy "$1" "$log" "${off:-0}" "$since")" || rc=$?
    [ "$rc" != 1 ] || { say "$text"; return 1; }
    if [ "$rc" = 0 ]; then
      [ "$good" != 0 ] || good="$(date +%s)"
      if [ $(($(date +%s) - good)) -ge "$SETTLE_S" ]; then rm -f "${ST:?}/unproven"; say "the engine is healthy"; return 0; fi
    else
      good=0
      [ "$(date +%s)" -lt "$end" ] || { say "not healthy after $HEALTH_MIN minutes: $text"; return 1; }
    fi
    sleep "$POLL_S"
  done
}

others() {  # others new|old: every job but the engine's; the release job last. One that fails does not stop the rest
  local l late="" bad=0
  for l in $LABELS; do [ "$l" != com.kaibot.auto-release ] || late="$l"; done
  for l in $(printf '%s\n' $LABELS | grep -v -x -e "$ENGINE_JOB" -e com.kaibot.auto-release) $late; do
    if [ "$1" = new ]; then install_plist "$l"; else cp -p "$ST/plists/$l.plist" "$LA/"; fi && load "$GUI" "$LA/$l.plist" || bad=1
  done
  return "$bad"
}
daemon_on() {  # daemon_on new|old
  [ -n "$DUSER" ] || return 0
  if [ "$1" = new ]; then
    folders "$DP.kaibo-original" "$ST/daemon.plist" && $SU install -m 644 -o root -g wheel "$ST/daemon.plist" "$DP" || return 1
  elif [ -f "$DP.kaibo-original" ]; then
    unload "system/$RUNNER_JOB" "$SU" && $SU mv -f "$DP.kaibo-original" "$DP" || return 1
  fi
  load system "$DP" "$SU"
}
jobs_there() {  # every job of the plan is loaded, and its file is where launchd finds it after a restart
  local l bad=0
  for l in $LABELS; do
    loaded "$GUI/$l" && [ -f "$LA/$l.plist" ] || { say "$l is not loaded"; bad=1; }
  done
  [ -z "$DUSER" ] || { loaded "system/$RUNNER_JOB" && [ -f "$DP" ]; } || { say "$RUNNER_JOB is not loaded"; bad=1; }
  return "$bad"
}

# ------------------------------------------------------------------------------------------------ the runner, .venv
runner_home() { local f="$DP"; [ ! -f "$f.kaibo-original" ] || f="$f.kaibo-original"; help_py value "$f" WorkingDirectory; }
relink() {  # relink OLD=NEW ...: the runner reads the engine's data through links with full paths
  local r
  help_py relink "$(at "$E0" "$E1")" "$@" || return 1
  if has runner; then help_py relink "$(at "$R0" "$R1")" "$@" || return 1; fi
  if [ -n "$DUSER" ]; then
    r="$(runner_home)"; [ -n "$r" ] || return 1
    (cd / && $SU -u "$DUSER" "$PY" - relink "$r" "$@") < "$HERE/move_to_kaibo_help.py" || return 1
  fi
}
daemon_there() {  # its user must pass through ~/Library (closed to others by macOS), and still not reach a secret
  [ -n "$DUSER" ] || return 0
  if [ ! -f "$ST/acl" ]; then
    : > "$ST/acl"; chmod +a "user:$DUSER allow search" "$HOME/Library" || return 1
  fi
  (cd / && $SU -u "$DUSER" test -r "$E1/data/trials.jsonl") || { say "$DUSER cannot read $E1/data"; return 1; }
  (cd / && $SU -u "$DUSER" "$PY" "$(runner_home)/scripts/runner_isolation_check.py" --engine "$E1" --secrets "$P/kaibot-secrets") ||
    { say "the isolation check has a FAIL line"; return 1; }
}

drop_new_venv() {  # the .venv made here, never the first one: that is $ST/venv-old
  local e; e="$(at "$E0" "$E1")"
  [ -d "$ST/venv-old" ] || return 1
  rm -f "${ST:?}/venv-made"
  [ ! -e "$e/.venv" ] || rm -rf "${e:?}/.venv"
}
names() { "$1/bin/python" -m pip list --format=freeze --disable-pip-version-check 2>/dev/null | sed 's/[=@ ].*//' | tr 'A-Z_' 'a-z-' | sort -u; }
new_venv() {  # scripts hold their folder's full path, so it is made anew, from the locked lists, as every start does
  local e="$ST/plists/$ENGINE_JOB.plist" old gone r
  [ ! -f "$ST/venv-made" ] || return 0
  if [ ! -d "$ST/venv-old" ]; then help_py rename "$E1/.venv" "$ST/venv-old" || return 1; fi
  cut_here half-venv
  drop_new_venv || return 1
  (cd "$E1" && env -u PYTHONDONTWRITEBYTECODE PATH="$(help_py value "$e" EnvironmentVariables.PATH)" \
    KAIBOT_ENV_FILE="$(help_py value "$e" EnvironmentVariables.KAIBOT_ENV_FILE)" \
    bash scripts/run_engine.sh --prepare --python) || return 1
  old="$(names "$ST/venv-old")"
  for r in research ml ""; do  # what the old one had beyond the engine's own list
    gone="$(comm -23 <(printf '%s\n' "$old") <(names "$E1/.venv"))"
    [ -n "$gone" ] && [ -n "$r" ] || break
    if grep -qiE "^($(echo $gone | tr ' ' '|'))==" "$E1/requirements-$r.txt" 2>/dev/null; then
      "$E1/.venv/bin/pip" install -q --disable-pip-version-check --require-hashes -r "$E1/requirements-$r.txt" || return 1
    fi
  done
  [ -z "$gone" ] || say "note: in no list, so not in the new .venv: $(echo $gone)"
  : > "$ST/venv-made"
}

phone_to_main() {  # never fails the move: the engine is what matters, and phone.sh update does the same
  local b="$F1/apps/mobile/.build" f
  for f in ios.sum android.sum xcode; do  # the app's projects hold full paths: set aside, made again at the next build
    [ ! -e "$b/$f" ] || { mkdir -p "$ST/phone-build" && mv -f "$b/$f" "$ST/phone-build/"; } || say "note: $b/$f stays"
  done
  git -C "$F1" fetch -q origin 2>/dev/null || { say "note: GitHub did not answer; $F1 stays on $PHONE_REF"; return 0; }
  if git -C "$F1" cat-file -e origin/main:apps/mobile/scripts/phone.sh 2>/dev/null; then
    if git -C "$F1" checkout -q -B main origin/main; then say "$F1 follows main."; else say "note: $F1 stays on $PHONE_REF"; fi
  else say "note: the phone app is not in main yet, so $F1 stays on $PHONE_REF."; fi
}

main "$@"; exit $?
