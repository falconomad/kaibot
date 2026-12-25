#!/usr/bin/env bash
# Pinned releases (issue #121, audit H4; audit 2 5.2, #682): the engine trades a tagged release, not whatever is on main.
#   ./scripts/release.sh --latest             pin the newest rel-YYYYMMDD-N tag (made by CI, .github/workflows/release.yml)
#                                             that GitHub confirms (--verify-origin; audit 6 O6-5, #1553: fails closed)
#   ./scripts/release.sh --newest             print that tag only (build_image.sh --latest); pins nothing
#   ./scripts/release.sh rel-20261126-1       pin this tag, when GitHub confirms it (as --latest) or this Mac pinned
#                                             it before (a roll-back); the engine switches to it at its next start
#   ./scripts/release.sh rel-20261126-1 --force  same, even during 09:30-16:00 ET (normally refused) or without
#                                             GitHub's word (an emergency: said loudly and written in the history)
#   ./scripts/release.sh main                 follow main again (git pull at every start; needs KAIBOT_FOLLOW_MAIN)
#   ./scripts/release.sh --clear              remove the pin: follow main (same as main)
#   ./scripts/release.sh --show               print the pin, what is checked out and the history
#   ./scripts/release.sh --status             used by run_engine.sh --check: the checkout against the last start's
#                                             record and the pin
#   ./scripts/release.sh --apply              used by run_engine.sh: check out the pin, print its label
#   ./scripts/release.sh --verify <tag>       is <tag> a release (annotated, on main, CI's record)? exit 0, or 1 and why
#   ./scripts/release.sh --verify-origin <tag>  the same, and GitHub confirms the release workflow made it from a green
#                                             soak of its commit (#1252, audit 4 O-1; needs the network: a pin by hand
#                                             should use it; the Mac's auto-release job checks the same before it pins)
# Exit codes of a pin: 0 pinned; 1 refused, nothing changed; 3 GitHub could not be read, so a tag named by hand was not
#   judged and nothing changed (try again later; the auto-release job waits for its next run).
# --show, --status and --verify only read what is on disk (#832): they fetch, check out and write nothing.
# The pin lives in data/RELEASE (not tracked by git); KAIBOT_RELEASE=<tag|main> overrides it for one start.
# A tag is accepted only when it is annotated (or signed), its commit is on main (origin/main when there is one), and
# (#841, audit 3 O-22, T-2) its message is the release workflow's record of a green simulation for that commit:
# `commit: <the tag's full commit>`, `soak-run: <run>` and `soak-seeds: <n> (0 failed)` (.github/workflows/release.yml
# writes it only after a green nightly soak and green DST seeds). A tag made by hand, or from a red soak, is refused
# at the pin, at the start and by --verify; --latest takes the newest tag that passes. The one exception is the hand
# release the engine ran before the workflow made releases (HAND_RELEASES: its name and commit).
# Unpinned (no pin) an engine start pins the newest verified release itself and says so (#841: pinned is the
# default, KAIBOT_FOLLOW_MAIN defaults to 0); with no verified release it is refused. It follows main only with
# KAIBOT_FOLLOW_MAIN=1 (the service's environment, else the .env), loudly at every start; a pin of `main` with 0 is
# refused. Every promotion is appended to data/release_history.log. Runbook: docs/ops/always_on.md.
# M20 9.3 (#727): pinning a tag also writes the host's promotion record ("<tag> <full commit>"), which an engine image
# checks before it starts (scripts/engine_entry.sh, KAIBOT_REQUIRE_PROMOTED=1 on the VM); `main` and --clear remove it.
# #841 (O-22): the record is data/promotion/promoted, OUTSIDE the engine container's volume (data/live is its /data,
# read-write); compose mounts data/promotion read-only at /promotion. data/live/promoted, where it was, is removed.
set -euo pipefail
cd "$(dirname "$0")/.."
PIN_FILE=data/RELEASE
HISTORY=data/release_history.log
PROMOTED=data/promotion/promoted  # the engine container's /promotion/promoted, mounted read-only (#841)
OLD_PROMOTED=data/live/promoted  # before #841: inside the container's read-write /data; removed whenever we write
# Releases made by hand before .github/workflows/release.yml made them, accepted without its record: "<tag>:<commit>"
# (Product, 29 Nov 2026: the code that last traded, before #817; docs/ops/auto_release.md). Never add to this list.
HAND_RELEASES="rel-20261130-1:06b4ad875a47e174adaff805d595f553d096bfef"

in_market_hours() {  # weekday 09:30-16:00 New York time (holidays are not known here: use --force)
  local dow hm
  if [ -n "${KAIBOT_FAKE_ET:-}" ]; then read -r dow hm <<<"$KAIBOT_FAKE_ET"  # tests: "<1-7> <HHMM>"
  else dow="$(TZ=America/New_York date +%u)"; hm="$(TZ=America/New_York date +%H%M)"; fi
  [ "$dow" -le 5 ] && [ "$((10#$hm))" -ge 930 ] && [ "$((10#$hm))" -lt 1600 ]
}

pin() {  # the release to trade: KAIBOT_RELEASE, else data/RELEASE, else nothing
  if [ -n "${KAIBOT_RELEASE:-}" ]; then echo "$KAIBOT_RELEASE"
  elif [ -f "$PIN_FILE" ]; then head -n1 "$PIN_FILE" | tr -d '[:space:]'
  fi
}

clean_tree() { git diff --quiet && git diff --cached --quiet; }

# KAIBOT_FOLLOW_MAIN (audit 2 5.2, #682): may an unpinned start follow main? The process environment when set there,
# else the .env (KAIBOT_ENV_FILE, as the engine reads its settings), else the default. #841 (audit 3 O-2): default 0,
# pinned is the default (an unpinned start pins the newest verified release); 1 follows main as before #841. Only an
# explicit 0 or 1 counts; anything else keeps the default and says so (as service_run.sh's switches).
FOLLOW_MAIN_DEFAULT=0
follow_main_value() {
  local v line env_file="${KAIBOT_ENV_FILE:-$HOME/Projects/kaibot-secrets/.env}"
  if [ -n "${KAIBOT_FOLLOW_MAIN+x}" ]; then v="$KAIBOT_FOLLOW_MAIN"
  else
    line="$(grep -E '^[[:space:]]*(export[[:space:]]+)?KAIBOT_FOLLOW_MAIN=' "$env_file" 2>/dev/null | tail -n 1)"
    v="${line#*=}"; v="${v%% \#*}"
    v="$(printf '%s' "$v" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')"
    v="${v#\"}"; v="${v%\"}"; v="${v#\'}"; v="${v%\'}"
  fi
  case "$v" in
    0|1) echo "$v" ;;
    "") echo "$FOLLOW_MAIN_DEFAULT" ;;
    *) echo "KAIBOT_FOLLOW_MAIN='$v' is not 0 or 1: the default ($FOLLOW_MAIN_DEFAULT) is used" >&2
       echo "$FOLLOW_MAIN_DEFAULT" ;;
  esac
}

unpinned() {  # $1 = the pin ("" or main). 0: go on (following main, said loudly); 1: refused (KAIBOT_FOLLOW_MAIN=0)
  local why="${1:+data/RELEASE or KAIBOT_RELEASE says 'main'}"
  why="${why:-nothing is pinned (no data/RELEASE) and no verified release is here to pin}"
  if [ "$(follow_main_value)" = 0 ]; then
    echo "REFUSED: $why and KAIBOT_FOLLOW_MAIN=0: this engine trades only a pinned release." >&2
    echo "Pin the newest CI-made release (one command): ./scripts/release.sh --latest" >&2
    echo "(or follow main for now: KAIBOT_FOLLOW_MAIN=1 in the .env). Nothing was started." >&2
    return 1
  fi
  echo "WARNING: UNPINNED ENGINE: $why, so this start runs whatever is on main now (KAIBOT_FOLLOW_MAIN=1)." >&2
  echo "WARNING: UNPINNED ENGINE: code nobody promoted can start here at any restart, also mid-session." >&2
  echo "WARNING: UNPINNED ENGINE: pin with ./scripts/release.sh --latest (docs/ops/always_on.md, #682)." >&2
  return 0
}

main_ref() {  # the ref a release must be on: origin/main when this clone has it, else the local main
  if git rev-parse -q --verify refs/remotes/origin/main >/dev/null; then echo refs/remotes/origin/main
  else echo refs/heads/main; fi
}

check_tag() {  # check_tag TAG: 0 when TAG is an annotated (or signed) tag whose commit is on main; else a reason
  local rel="$1" target ref
  target="$(git rev-parse -q --verify "refs/tags/$rel^{commit}" 2>/dev/null)" || { echo "no tag '$rel'"; return 1; }
  if [ "$(git cat-file -t "refs/tags/$rel" 2>/dev/null)" != tag ]; then
    echo "'$rel' is a lightweight tag: a release must be an annotated or signed tag (CI's release workflow makes them)"
    return 1
  fi
  ref="$(main_ref)"
  if ! git merge-base --is-ancestor "$target" "$ref" 2>/dev/null; then
    echo "'$rel' ($(git rev-parse --short "$target")) is not on main (${ref#refs/}): only a merged commit can be a release"
    return 1
  fi
  ci_record "$rel" "$target"
}

ci_record() {  # ci_record TAG COMMIT: 0 when TAG's message is the release workflow's record of a green simulation
  # for COMMIT (#841: the same rule as scripts/auto_release.py's ci_record), or TAG is a listed hand release
  local rel="$1" target="$2" msg c seeds
  case " $HAND_RELEASES " in *" $rel:$target "*) return 0 ;; esac
  msg="$(git for-each-ref --format='%(contents)' "refs/tags/$rel" 2>/dev/null)"
  c="$(printf '%s\n' "$msg" | sed -n 's/^commit: \([0-9a-f]\{40\}\)[[:space:]]*$/\1/p' | head -n 1)"
  if [ -z "$c" ]; then
    echo "'$rel' has no release-workflow record in its message (a tag made by hand?): a release needs a green soak" \
         "and green seeds (.github/workflows/release.yml makes them)"
    return 1
  fi
  if [ "$c" != "$target" ]; then
    echo "'$rel' records commit ${c:0:7}, but the tag points at ${target:0:7}"; return 1
  fi
  if ! grep -Eq '^soak-run: [0-9]+' <<<"$msg"; then
    echo "'$rel' records no soak run: a release needs a green nightly soak"; return 1
  fi
  seeds="$(printf '%s\n' "$msg" | sed -n 's/^soak-seeds: \([0-9][0-9]*\) (0 failed)[[:space:]]*$/\1/p' | head -n 1)"
  if [ -z "$seeds" ] || [ "$seeds" -le 0 ]; then
    echo "'$rel' records no green seed count (soak-seeds: N (0 failed)): a red soak is never a release"; return 1
  fi
}

PROFILES=src/kaibot/engine/run_profile.py  # a release without it cannot run on migration 0103 (audit 8, O10-3)

schema_ok() {  # schema_ok TAG: 1 (why on stdout) when TAG is from before the run profiles and production has 0103. Asks
  # production's level only for such a tag; an unreadable level warns and goes on (a roll-back while Supabase is down)
  local py level
  git cat-file -e "refs/tags/$1^{commit}:$PROFILES" 2>/dev/null && return 0
  git cat-file -e "$(main_ref):$PROFILES" 2>/dev/null || return 0
  if ! py="$(verifier_py)" || ! level="$("$py" scripts/auto_release.py --repo "$PWD" --schema-level 2>/dev/null)"; then
    echo "WARNING: could not read production's schema level. '$1' cannot run once migration 0103 is applied." >&2
    return 0
  fi
  [ "$level" -lt 103 ] && return 0
  echo "'$1' is from before the run profiles and production has migration 0103 (level $level): it cannot run on it." \
       "Pin a newer release (add --force only if you know why)"
  return 1
}

latest_local() {  # the newest rel-YYYYMMDD-N tag that passes check_tag (what is on disk only), "" when none
  local t
  for t in $(git tag --list 'rel-[0-9]*' --sort=-v:refname 2>/dev/null); do
    check_tag "$t" >/dev/null 2>&1 && { echo "$t"; return 0; }
  done
  return 0
}

verifier_py() {  # a Python 3.11+ for scripts/auto_release.py (datetime.UTC); macOS's /usr/bin/python3 is 3.9
  local p
  for p in .venv/bin/python python3.13 python3.12 python3.11 python3; do
    command -v "$p" >/dev/null 2>&1 || continue
    "$p" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null && { echo "$p"; return 0; }
  done
  return 1
}

origin_ok() {  # origin_ok TAG (audit 6 O6-5, #1553): does GitHub confirm the release workflow made TAG (#1252,
  # auto_release.py provenance)? 0 yes; 1 refused (the reason on stdout); 3 GitHub could not be read, or no Python
  # 3.11+ to ask it: fail closed, never "pick an older one instead"
  local py text rc=0
  py="$(verifier_py)" || { echo "no Python 3.11+ here to ask GitHub about '$1' (brew install python@3.13)"; return 3; }
  text="$("$py" scripts/auto_release.py --repo "$PWD" --verify-origin "$1" 2>&1)" || rc=$?
  [ "$rc" = 0 ] && return 0
  printf '%s\n' "$text" | tail -n 1
  if [ "$rc" != 1 ] || grep -q "could not read" <<<"$text"; then return 3; fi
  return 1
}

latest_tag() {  # the newest rel-YYYYMMDD-N tag that is a release (check_tag) AND that GitHub confirms the release
  # workflow made (audit 6 O6-5, #1553: the message alone is anyone's text); "" when there is none, or when GitHub
  # cannot be asked (fail closed). Each tag skipped is said on stderr. --latest, an unpinned start and
  # build_image.sh --latest use it; --show and --status only read the disk (latest_local)
  local t why rc
  for t in $(git tag --list 'rel-[0-9]*' --sort=-v:refname 2>/dev/null); do
    check_tag "$t" >/dev/null 2>&1 || continue
    rc=0; why="$(origin_ok "$t")" || rc=$?
    case "$rc" in
      0) echo "$t"; return 0 ;;
      1) echo "skipped $t: not made by the release workflow (GitHub): $why" >&2 ;;
      *) echo "could not confirm $t with GitHub ($why): no release is chosen (fail closed; try again later)" >&2
         return 0 ;;
    esac
  done
  return 0
}

pinned_before() {  # pinned_before TAG COMMIT [forced]: does the history say this Mac pinned TAG on COMMIT before?
  # Without `forced`, a pin that only --force allowed (not confirmed by GitHub) does not count
  [ -f "$HISTORY" ] && awk -v t="$1" -v c="$2" -v all="${3:-}" \
    '$2 == t && length($3) >= 7 && index(c, $3) == 1 && (all != "" || !/\(not confirmed by GitHub\)/) { f = 1 }
     END { exit !f }' "$HISTORY"
}

confirmed() {  # confirmed TAG FORCE: may TAG, named by hand, be pinned? As --latest, GitHub must confirm that the
  # release workflow made it. 0: yes; 1: refused (said); 2: pinned without GitHub's word; 3: GitHub could not be read
  # (said; the reason is the last line, the auto-release job repeats it). Accepted without asking: the listed hand
  # release, and a tag this Mac pinned before on the same commit (the auto-release job's way back from a bad release
  # must not wait for GitHub). One that only --force ever pinned counts as that only while GitHub cannot be read:
  # when GitHub answers no, it needs --force again
  local rel="$1" why target rc=0
  target="$(git rev-parse "refs/tags/$rel^{commit}")"
  case " $HAND_RELEASES " in *" $rel:$target "*) return 0 ;; esac
  if pinned_before "$rel" "$target"; then
    echo "$rel was pinned here before, on the same commit: GitHub is not asked again." >&2
    return 0
  fi
  why="$(origin_ok "$rel")" || rc=$?
  [ "$rc" != 0 ] || return 0
  if [ "$rc" = 3 ] && pinned_before "$rel" "$target" forced; then
    echo "WARNING: NOT CONFIRMED: GitHub could not be read ($why). $rel was pinned here before, with --force: going on." >&2
    return 2
  fi
  if [ "$2" = 1 ]; then
    echo "WARNING: NOT CONFIRMED: GitHub does not say that the release workflow made $rel: $why" >&2
    echo "WARNING: NOT CONFIRMED: pinned only because of --force. Go back soon: ./scripts/release.sh --latest" >&2
    return 2
  fi
  echo "(In an emergency only, and only if you know this tag: add --force.)"
  if [ "$rc" = 3 ]; then
    echo "Not pinned: GitHub could not be asked about $rel, try again later: $why. Nothing was changed."; return 3
  fi
  echo "Refused: GitHub does not confirm that the release workflow made $rel: $why. Nothing was changed."
  return 1
}

# write_pin REL: the pin and, for a release, the host's promotion record, outside the engine's volume (#841). Both are
# written beside their files first and then moved, so a full disk changes neither (1) instead of emptying the pin.
write_pin() {
  mkdir -p "${PIN_FILE%/*}" "${PROMOTED%/*}" || return 1
  if ! { echo "$1" > "$PIN_FILE.tmp"; } \
     || { [ "$1" != main ] && ! { echo "$1 $(git rev-parse "refs/tags/$1^{commit}")" > "$PROMOTED.tmp"; }; }; then
    rm -f "$PIN_FILE.tmp" "$PROMOTED.tmp"; return 1
  fi
  mv "$PIN_FILE.tmp" "$PIN_FILE" || return 1
  if [ "$1" = main ]; then rm -f "$PROMOTED"; else mv "$PROMOTED.tmp" "$PROMOTED" || return 1; fi
  rm -f "$OLD_PROMOTED"
}

history_line() {  # history_line LINE: the pin is already made, so a line that cannot be written is told and stops nothing
  { echo "$(date -u +%FT%TZ) $1" >> "$HISTORY"; } || echo "Note: $HISTORY could not be written (is the disk full?)." >&2
}

auto_pin() {  # #841: nothing pinned and KAIBOT_FOLLOW_MAIN=0 (the default): pin the newest verified release now
  local rel
  git fetch -q --tags 2>/dev/null || echo "(could not fetch tags; using the tags already here)" >&2
  rel="$(latest_tag)"
  [ -n "$rel" ] || return 1
  write_pin "$rel" || { echo "The pin could not be written (is the disk full?)." >&2; return 1; }
  history_line "$rel $(git rev-parse --short "$rel^{commit}") pinned at an unpinned start (default, #841)"
  echo "Nothing was pinned: pinned the newest verified release $rel (KAIBOT_FOLLOW_MAIN=0, the default since #841)." >&2
  echo "$rel"
}

apply() {  # stdout: the label to record ("" when nothing is pinned); messages on stderr
  local rel target why
  rel="$(pin)"
  if [ -z "$rel" ] && [ "$(follow_main_value 2>/dev/null)" = 0 ]; then
    rel="$(auto_pin)" || rel=""
  fi
  if [ -z "$rel" ] || [ "$rel" = main ]; then unpinned "$rel" || return 1; fi
  [ -n "$rel" ] || return 0
  if [ "$rel" = main ]; then
    if [ "$(git rev-parse --abbrev-ref HEAD)" != main ]; then
      clean_tree || { echo "Local changes in $(pwd): not switching to main. Commit or stash them first." >&2; return 1; }
      git checkout -q main >&2
    fi
    git pull --ff-only -q >&2 2>/dev/null || echo "(could not pull the latest code; running what is here)" >&2
    echo "main@$(git rev-parse --short HEAD)"
    return 0
  fi
  git fetch -q --tags 2>/dev/null || echo "(could not fetch tags; using the tags already here)" >&2
  target="$(git rev-parse -q --verify "refs/tags/$rel^{commit}" 2>/dev/null)" || {
    echo "Release '$rel' does not exist (pinned in ${KAIBOT_RELEASE:+KAIBOT_RELEASE}${KAIBOT_RELEASE:-$PIN_FILE})." \
         "List them with: git tag --list 'rel-*'" >&2; return 1; }
  why="$(check_tag "$rel")" || { echo "Release refused: $why. Nothing was started." >&2; return 1; }
  if [ "$(git rev-parse HEAD)" != "$target" ]; then
    clean_tree || { echo "Local changes in $(pwd): not switching to release $rel. Commit or stash them first." >&2
                    return 1; }
    git checkout -q --detach "$target" >&2
    echo "Switched to release $rel ($(git rev-parse --short HEAD))." >&2
  fi
  echo "$rel@$(git rev-parse --short HEAD)"
}

status() {  # --status (#832, audit 3 O-4): read-only. What is checked out against what the last engine start recorded
  # (data/live/running_commit, written by run_engine.sh at a start) and against the pin, from what is on disk: nothing
  # is fetched, checked out or written. A line that needs the owner's eye starts with "  WARNING:".
  local head short rec label rel target behind ahead
  head="$(git rev-parse HEAD 2>/dev/null || true)"
  short="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
  echo "code on disk (--check fetches, pulls, checks out and installs nothing):"
  echo "  checked out: $(git describe --tags --always 2>/dev/null || echo unknown) ($short)"
  rec="$(head -n1 data/live/running_commit 2>/dev/null | tr -d '[:space:]' || true)"
  label="$(head -n1 data/live/running_release 2>/dev/null || true)"
  if [ -z "$rec" ]; then
    echo "  last start:  none recorded here (no data/live/running_commit)"
  elif [ "$rec" = "$head" ]; then
    echo "  last start:  ${rec:0:7}${label:+ ($label)}: the checkout has not moved since: ok"
  else
    echo "  last start:  ${rec:0:7}${label:+ ($label)}"
    echo "  WARNING: the checkout has moved since that start: it is at $short, the start ran ${rec:0:7}. An engine still"
    echo "  running from that start loads the files of $short for whatever it has not imported yet. Never git pull or"
    echo "  git checkout in this folder. Outside 09:30-16:00 New York: ./scripts/service.sh restart"
  fi
  rel="$(pin || true)"
  if [ -z "$rel" ] || [ "$rel" = main ]; then
    if [ "$(follow_main_value 2>/dev/null)" = 1 ]; then
      echo "  pinned:      ${rel:-nothing}: the next engine start pulls main (KAIBOT_FOLLOW_MAIN=1)"
    else
      if [ -z "$rel" ] && [ -n "$(latest_local)" ]; then
        echo "  pinned:      nothing: the next engine start pins $(latest_local), the newest verified release, once GitHub confirms it (KAIBOT_FOLLOW_MAIN=0)"
      else
        echo "  pinned:      ${rel:-nothing}: the next engine start is refused (KAIBOT_FOLLOW_MAIN=0): ./scripts/release.sh --latest"
      fi
    fi
    return 0
  fi
  target="$(git rev-parse -q --verify "refs/tags/$rel^{commit}" 2>/dev/null || true)"
  if [ -z "$target" ]; then
    echo "  pinned:      $rel: not among the tags on disk (nothing is fetched here); the next engine start fetches it"
  elif [ "$target" = "$head" ]; then
    echo "  pinned:      $rel (${target:0:7}): checked out: ok"
  else
    behind="$(git rev-list --count "HEAD..$target" 2>/dev/null || echo '?')"
    ahead="$(git rev-list --count "$target..HEAD" 2>/dev/null || echo '?')"
    echo "  pinned:      $rel (${target:0:7}): not checked out (the checkout is $behind commit(s) behind it and $ahead" \
         "ahead); the next engine start switches to it"
  fi
}

# #832, #904: --show, --status and --verify are look-only: no git call of theirs may start git's automatic
# maintenance or gc (it writes .git/objects), as with `git -c maintenance.auto=false -c gc.auto=0`
case "${1:-}" in --show|--status|--verify|--verify-origin) export GIT_CONFIG_PARAMETERS="${GIT_CONFIG_PARAMETERS:+$GIT_CONFIG_PARAMETERS }'maintenance.auto'='false' 'gc.auto'='0'" ;; esac
case "${1:-}" in
  --apply) apply; exit ;;
  --status) export GIT_OPTIONAL_LOCKS=0; status; exit 0 ;;
  --verify-origin)  # #1252: --verify, then GitHub's record of the runs the tag names (auto_release.py provenance)
    [ -n "${2:-}" ] || { echo "usage: release.sh --verify-origin <tag>"; exit 2; }
    check_tag "$2" || exit 1
    PY="$(verifier_py)" || { echo "no Python 3.11+ here to ask GitHub (brew install python@3.13)"; exit 3; }
    exec "$PY" scripts/auto_release.py --repo "$PWD" --verify-origin "$2" ;;
  --newest)  # audit 6 O6-5 (#1553): print the newest release GitHub confirms (build_image.sh --latest); pins nothing
    git fetch -q --tags 2>/dev/null || echo "(could not fetch tags; using the tags already here)" >&2
    T="$(latest_tag)"; [ -n "$T" ] || exit 1; echo "$T"; exit 0 ;;
  --verify)  # #832: a question only. A tag that is not here yet is fetched by the caller that needs it
    [ -n "${2:-}" ] || { echo "usage: release.sh --verify <tag>"; exit 2; }
    check_tag "$2"; exit ;;
  --show)
    export GIT_OPTIONAL_LOCKS=0
    echo "pinned:      $(pin || true)${KAIBOT_RELEASE:+ (from KAIBOT_RELEASE)}"
    [ -n "$(pin)" ] || echo "             (nothing pinned: the next start pins the newest verified release; it pulls main only while KAIBOT_FOLLOW_MAIN=1)"
    echo "follow main: KAIBOT_FOLLOW_MAIN=$(follow_main_value 2>/dev/null) (1: an unpinned start follows main; 0, the default: it pins the newest verified release)"
    echo "newest rel:  $(latest_local) (on disk; --latest and a start also ask GitHub, #1553)"
    # audit 4 O-6 (#1255): how far main is ahead of what is pinned, and the auto-release job's last reason (why not
    # newer). From this clone only: as of its last fetch (`git fetch` refreshes it; --show itself fetches nothing)
    P="$(pin || true)"; MREF="$(main_ref)"
    if [ -n "$P" ] && [ "$P" != main ] && git rev-parse -q --verify "refs/tags/$P^{commit}" >/dev/null; then
      echo "main ahead:  $(git rev-list --count "refs/tags/$P..$MREF") commit(s) on ${MREF#refs/} are not in $P" \
           "(as of $(git log -1 --format=%cd --date=format:'%Y-%m-%d %H:%M' "$MREF" 2>/dev/null || echo '?'), the newest" \
           "commit this clone has)"
    fi
    AR_LOG="${KAIBOT_LOG_DIR:-$HOME/Library/Logs/kaibot}/auto_release.log"
    [ -f "$AR_LOG" ] && echo "auto-release: $(grep -v '^\s*$' "$AR_LOG" | tail -n 1 | cut -c1-300)"
    echo "checked out: $(git describe --tags --always 2>/dev/null) ($(git rev-parse --short HEAD))"
    echo "promoted:    $(cat "$PROMOTED" 2>/dev/null || echo 'nothing (an image with KAIBOT_REQUIRE_PROMOTED=1 refuses to start)')"
    [ -f data/live/running_release ] && echo "last start:  $(cat data/live/running_release)"
    [ -f "$HISTORY" ] && { echo "history (last 5):"; tail -n5 "$HISTORY"; }
    exit 0 ;;
  --clear)
    rm -f "$PIN_FILE" "$PROMOTED" "$OLD_PROMOTED"; mkdir -p data
    echo "$(date -u +%FT%TZ) cleared by $(id -un)" >> "$HISTORY"
    echo "Pin removed: the next start pins the newest verified release (or follows main, only while KAIBOT_FOLLOW_MAIN=1)."; exit 0 ;;
  ""|-h|--help) sed -n '2,26p' "$0"; exit 2 ;;
esac

REL="$1"; FORCE=0; ASKED=0; UNSURE=""
[ "${2:-}" = --force ] && FORCE=1
if [ "$REL" = --latest ]; then
  git fetch -q --tags 2>/dev/null || echo "(could not fetch tags; using the tags already here)"
  REL="$(latest_tag)"
  [ -n "$REL" ] || { echo "No verified rel-* tag yet that GitHub confirms the release workflow made (or GitHub could not be asked:"
                     echo "see the lines above). Nothing was changed. Run the release workflow first (GitHub > Actions >"
                     echo "release > Run workflow), or try again when GitHub answers."; exit 1; }
  echo "Newest release: $REL"; ASKED=1  # latest_tag asked GitHub
fi
if in_market_hours && [ "$FORCE" = 0 ]; then
  echo "Refused: it is 09:30-16:00 in New York. Promote releases outside market hours, or add --force"
  echo "(a running engine keeps its code until its next start either way)."; exit 1
fi
if [ "$REL" != main ]; then
  git fetch -q --tags 2>/dev/null || echo "(could not fetch tags; using the tags already here)"
  git rev-parse -q --verify "refs/tags/$REL^{commit}" >/dev/null || {
    echo "No tag '$REL'. Existing tags (newest first):"; git tag --sort=-creatordate | head -n5; exit 1; }
  WHY="$(check_tag "$REL")" || { echo "Refused: $WHY. Nothing was changed."; exit 1; }
  if [ "$FORCE" = 0 ]; then WHY="$(schema_ok "$REL")" || { echo "Refused: $WHY. Nothing was changed."; exit 1; }; fi
  if [ "$ASKED" = 0 ]; then
    RC=0; confirmed "$REL" "$FORCE" || RC=$?
    case "$RC" in 0) ;; 2) UNSURE=" (not confirmed by GitHub)" ;; *) exit "$RC" ;; esac
  fi
else
  echo "Note: 'main' is not a release: every start follows main (only while KAIBOT_FOLLOW_MAIN=1; with 0 it refuses)."
fi
mkdir -p data/live
SHA="$([ "$REL" = main ] && echo main || git rev-parse --short "$REL^{commit}")"
write_pin "$REL" || { echo "Refused: the pin could not be written (is the disk full?). Still pinned: $(pin)"; exit 1; }
history_line "$REL $SHA by $(id -un)$([ "$FORCE" = 1 ] && echo ' (forced)')$UNSURE"
echo "Pinned $REL ($SHA). The engine switches to it at its next start."
echo "To switch now (outside market hours): ./scripts/service.sh restart  (or Ctrl-C and ./scripts/run_engine.sh)"
