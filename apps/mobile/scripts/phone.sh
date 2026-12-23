#!/usr/bin/env bash
# Puts the kaibo app on the owner's own phones, built on her Mac with Xcode and Android Studio (README.md, "For you").
# No store, no Expo account, nothing paid. It never touches the engine, its folder or the database.
#   ./scripts/phone.sh iphone    builds the app and installs it on the connected iPhone; again after 7 days to renew it
#   ./scripts/phone.sh android   builds an app file for Android and installs it on the connected phone, if there is one
#   ./scripts/phone.sh xcode     opens the app in Xcode, ready to press Run;  studio: the same in Android Studio
#   ./scripts/phone.sh check     only says what is missing
#   ./scripts/phone.sh update    gets the newest version of the app's code
# Other ways, with the Expo Go app and a free Expo account: expo-try (needs the Mac), expo-publish (does not).
set -euo pipefail
cd "$(dirname "$0")/.."
HERE=$(pwd -P) OUT="$PWD/.build"
XCODE_MIN=26.4 IOS_MIN=16.4 JDK_MIN=17 API=37          # Expo SDK 58 (docs.expo.dev/versions/v58.0.0)
KEYS="$HOME/kaibo-android-key"
MINE="$HOME/.kaibo-phone"                                 # what this Mac remembers, also when the folder is made anew
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin" LANG="${LANG:-en_US.UTF-8}" EXPO_NO_TELEMETRY=1 EXPO_NO_GIT_STATUS=1
say() { printf '\n%s\n' "$*"; }
ok() { printf '  ok   %s\n' "$*"; }
stop() { SAID=1; printf '\nStopped: %s\n' "$*" >&2; exit 1; }
# Whatever ends this script without a sentence of its own still gets one (128 and more: she stopped it herself).
SAID=""
ending() { local c=$?; rm -f .expo-settings; [ $c = 0 ] || [ $c -ge 128 ] || [ -n "$SAID" ] || printf '\nStopped: something went wrong that this script does not know. Run it again; if it stops here again, send Claude the last 30 lines above.\n' >&2; }
trap ending EXIT
# at_least 26.4 26.2 -> no
at_least() { [ "$(printf '%s\n%s\n' "$1" "$2" | sort -t. -k1,1n -k2,2n -k3,3n | head -1)" = "$1" ]; }
# Behind everything else on this Mac: the engine runs here too.
low() { if command -v taskpolicy >/dev/null; then taskpolicy -c utility nice -n 15 "$@"; else nice -n 15 "$@"; fi; }

own_folder() {
  local main lib; main=$(cd "$HOME/Projects/kaibot" 2>/dev/null && pwd -P || true)
  case "$HERE/" in */kaibot-runner/*) stop "this is the engine's folder. Use the copy for the phones: ~/Projects/kaibo-phone (README.md)." ;; esac
  # the engine's home after the move to one kaibo folder (docs/ops/one_kaibo_folder.md)
  lib=$(cd "$HOME/Library/Kaibo" 2>/dev/null && pwd -P || echo "$HOME/Library/Kaibo")
  case "$HERE/" in "$lib"/*) stop "this is the engine's folder. Use the copy for the phones: ~/Projects/kaibo (README.md)." ;; esac
  [ -z "$main" ] || case "$HERE/" in "$main"/*) stop "this is the engine's folder. Use the copy for the phones: ~/Projects/kaibo-phone (README.md)." ;; esac
}
# A build takes the Mac for up to 40 minutes: in New York's time, summer and winter, not from 08:00 (90 minutes before the open)
# until 16:30, half an hour after the close.
quiet_hours() {
  node -e '
    const src = require("fs").readFileSync("../web/src/lib/nyse.ts", "utf8"), off = src.slice(src.indexOf("HOLIDAYS"), src.indexOf("]);")).match(/\d{4}-\d\d-\d\d/g);
    const now = process.env.PHONE_NOW ? new Date(process.env.PHONE_NOW) : new Date(), from = 8 * 60, to = 16 * 60 + 30;
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).formatToParts(now).map((x) => [x.type, x.value]));
    const min = Number(p.hour) * 60 + Number(p.minute);
    if (["Sat", "Sun"].includes(p.weekday) || off.includes(`${p.year}-${p.month}-${p.day}`) || min < from || min >= to) process.exit(0);
    const at = (m) => new Date(now.getTime() + (m - min) * 60000).toTimeString().slice(0, 5);
    console.error(`\nStopped: the US market is open or opens soon, and kaibo works on this Mac. Build before ${at(from)} or after ${at(to)} today, or at the weekend.`);
    process.exit(1);' || { SAID=1; exit 1; }
}
# First build or not, some room must stay: the engine writes to the same disk.
free_gb() {
  local gb; gb=$(df -Pk . | awk 'NR==2 { print int($4 / 1048576) }')
  if [ "$gb" -lt "$1" ]; then
    say "This Mac has $gb GB free; it needs $1, so that kaibo's own work keeps its room. These four only remove things that are made again when needed. Quit Xcode, then paste them one by one:"
    echo "  brew cleanup --prune=all"
    echo "  npm cache clean --force"
    echo "  rm -rf ~/Library/Developer/Xcode/DerivedData"
    echo "  xcrun simctl delete unavailable"
    stop "too little space. Then run this again. If it is still too little: empty the Bin."
  fi
  ok "disk: $gb GB free"
}
# What a build leaves behind, measured, and then the part that is not needed any more is removed.
used() { du -sk "$@" 2>/dev/null | awk '{ s += $1 } END { printf "%.1f", s / 1048576 }'; }
# A Node that fits, wherever it lives. Homebrew's newest one is often an odd number (25), which Expo does not support: the
# fitting one is used for everything started here, and the Mac's own stays as it is.
node_fits() { "$1" -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit((a === 22 && b >= 13) || (a === 24 && b >= 3) || (a >= 26 && a % 2 === 0) ? 0 : 1)' 2>/dev/null; }
node_ok() {
  local d now kegs; now=$(command -v node || true)
  if [ -z "$now" ] || ! node_fits "$now"; then
    NODE_BINARY=""
    kegs=${PHONE_KEGS:-/opt/homebrew/opt}
    for d in "$kegs"/node@24/bin "$kegs"/node@22/bin "$kegs"/node@26/bin /usr/local/opt/node@2[246]/bin "$HOME"/.nvm/versions/node/v2[246].*/bin "$HOME"/.local/share/fnm/node-versions/v2[246].*/installation/bin "$HOME/Library/Application Support/fnm/node-versions"/v2[246].*/installation/bin "$HOME"/.volta/tools/image/node/2[246].*/bin "${PHONE_LOCAL:-/usr/local/bin}"; do
      [ -n "$NODE_BINARY" ] || { [ -x "$d/node" ] && node_fits "$d/node" && NODE_BINARY="$d/node"; } || true
    done
    [ -n "$NODE_BINARY" ] || stop "this needs Node 24${now:+; the Mac has $("$now" -v), and it can stay}. In Terminal: brew install node@24   Then run this again; it finds it by itself."
    export PATH="${NODE_BINARY%/node}:$PATH"; now=$NODE_BINARY
  fi
  export NODE_BINARY="$now"
  ok "Node $("$now" -v)"
}
parts() {
  if [ ! -d node_modules ] || [ ! node_modules -nt package-lock.json ]; then
    say "Getting the app's parts (a few minutes the first time) ..."
    low npm ci --no-audit --no-fund || stop "the parts did not all arrive. Check the internet connection and run this again. If it stops here again, send Claude the lines above."
    touch node_modules
  fi
}

# --- the two public values -----------------------------------------------------------------------------------------
# Only a publishable key may go into an app: a secret one opens the whole database to whoever holds the phone.
public() {
  case "$1" in
    "") stop "the key is missing. Delete apps/mobile/.env and run this again." ;;
    sb_publishable_*) ;;
    sb_secret_*) stop "that is a SECRET key. Use the publishable one (sb_publishable_...)." ;;
    *) KEY="$1" node -e 'const p = process.env.KEY.split("."); let r; try { r = JSON.parse(Buffer.from(p[1], "base64url")).role } catch {} process.exit(r === "anon" ? 0 : 1)' \
      || stop "that is not the publishable key. It starts with sb_publishable_." ;;
  esac
}
settings() {
  local url key
  [ -f .env ] || cp phone.defaults .env
  url=$(sed -n 's/^EXPO_PUBLIC_SUPABASE_URL=//p' .env); key=$(sed -n 's/^EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY=//p' .env)
  case "$url" in https://*) ;; *) stop "the address in apps/mobile/.env does not start with https://. Delete that file and run this again." ;; esac
  public "$key"
  # a folder from an earlier version may lack it: without it there are no logos and no live prices
  if ! grep -q '^EXPO_PUBLIC_WEB_URL=https://' .env; then
    { grep -v '^EXPO_PUBLIC_WEB_URL=' .env || true; grep '^EXPO_PUBLIC_WEB_URL=' phone.defaults; } > .env.new; mv .env.new .env
    ok "the web address was missing in the settings; added (logos and live prices need it)"
  fi
  ok "settings of your own kaibo"
}
# The generated project (ios/ or android/, not in git) is made again only when what it is made from has changed. What was
# chosen in Xcode is kept all the same: the team, the app's name, the iPhone and the windows.
project() {
  local sum keep="$OUT/keep"; sum=$({ cat app.json app.config.js package-lock.json assets/*.png; echo "2 ${KAIBO_IOS_ID:-}"; } | shasum | cut -c1-40)
  if [ ! -d "$1" ] || [ "$(cat "$OUT/$1.sum" 2>/dev/null)" != "$sum" ]; then
    say "Preparing the $2 project ..."
    rm -rf "$keep"; mkdir -p "$keep"
    if [ "$1" = ios ] && [ -d ios ]; then (cd ios && find . -name xcuserdata -type d -not -path './Pods/*' -exec tar cf - {} + 2>/dev/null) > "$keep/xcode.tar" || true; fi
    if [ "$1" = android ] && [ -d android/.idea ]; then cp -R android/.idea "$keep/"; fi
    rm -rf "./$1"
    npx expo prebuild --platform "$1" --no-install || stop "the $2 project could not be prepared. Send Claude the lines above."
    if [ "$1" = ios ]; then
      # Run in Xcode makes the finished app, which opens without the Mac, not the one that waits for a server on it
      node -e 'const fs = require("fs"), f = "ios/kaibo.xcodeproj/xcshareddata/xcschemes/kaibo.xcscheme"; if (fs.existsSync(f)) fs.writeFileSync(f, fs.readFileSync(f, "utf8").replace(/(<LaunchAction\s+buildConfiguration = )"Debug"/, "$1\"Release\""))'
      (cd ios && low pod install) || stop "CocoaPods did not finish. Check the internet connection and run this again. If it stops here again, send Claude the last lines above."
      if [ -s "$keep/xcode.tar" ]; then (cd ios && tar xf "$keep/xcode.tar") || true; fi
    elif [ -d "$keep/.idea" ]; then cp -R "$keep/.idea" android/; fi
    echo "$sum" > "$OUT/$1.sum"
  fi
  if [ "$1" = ios ]; then
    # Xcode's own steps look for Node here, whatever Terminal has
    printf 'export NODE_BINARY="%s"\nexport PATH="%s:$PATH"\nexport KAIBO_IOS_ID="%s"\n' "$NODE_BINARY" "${NODE_BINARY%/node}" "$KAIBO_IOS_ID" > ios/.xcode.env.local
  fi
}

# --- iPhone ---------------------------------------------------------------------------------------------------------
UDID="" PHONE=""
# The app's name at Apple belongs to whoever registers it first, in the whole world: one of this Mac's own, made once.
app_id() {
  local x; x=$(sed -n 's/.*PRODUCT_BUNDLE_IDENTIFIER = "\{0,1\}\([A-Za-z0-9.-]*\)"\{0,1\};.*/\1/p' ios/kaibo.xcodeproj/project.pbxproj 2>/dev/null | head -1) || true
  # changed in Xcode: that one is hers from now on
  if [ -n "$x" ] && [ "$x" != "$(cat "$MINE/iphone-name" 2>/dev/null)" ]; then mkdir -p "$MINE"; echo "$x" > "$MINE/iphone-name"; fi
  [ -s "$MINE/iphone-name" ] || { mkdir -p "$MINE"; node -p '"dev.kaibo.p" + require("crypto").randomBytes(5).toString("hex")' > "$MINE/iphone-name"; }
  KAIBO_IOS_ID=$(cat "$MINE/iphone-name"); export KAIBO_IOS_ID
}
iphone_check() {
  local v sdk
  [ "$(uname)" = Darwin ] || stop "an iPhone app can only be built on a Mac."
  case "$(xcode-select -p 2>/dev/null)" in *Xcode*) ;; *) [ ! -d /Applications/Xcode.app ] || export DEVELOPER_DIR=/Applications/Xcode.app/Contents/Developer ;; esac
  v=$(xcodebuild -version 2>/dev/null | awk 'NR == 1 { print $2 }') || true
  [ -n "$v" ] || stop "Xcode does not answer. Open Xcode once, click Agree and Install if it asks, wait until it is done, then run this again."
  at_least "$XCODE_MIN" "$v" || stop "Xcode is $v; this needs $XCODE_MIN or later. App Store > Updates > Xcode > Update. If no update is offered, update macOS first (System Settings > General > Software Update)."
  xcodebuild -license check >/dev/null 2>&1 || stop "Xcode's terms are not accepted yet. Open Xcode once and click Agree, then run this again."
  xcodebuild -checkFirstLaunchStatus >/dev/null 2>&1 || stop "Xcode wants to install its own parts. Open Xcode once, click Install, wait until it is done, then run this again."
  ok "Xcode $v"
  command -v pod >/dev/null || stop "CocoaPods is missing. In Terminal: brew install cocoapods   (without Homebrew: sudo gem install cocoapods). Then run this again."
  ok "CocoaPods $(pod --version 2>/dev/null | tail -1)"
  team
  if [ -n "$TEAM" ]; then ok "Apple team $TEAM"; elif [ "${1:-}" != open ]; then
    stop "Xcode does not know your Apple ID yet. In Xcode: menu Xcode > Settings > Accounts (it may say Apple Accounts) > + > Apple ID, and sign in. Then run this again."
  fi
  sdk=$(xcrun --sdk iphoneos --show-sdk-version 2>/dev/null) || true
  if [ "${1:-}" = open ]; then (iphone_find "$sdk") || say "That is fine for now: Xcode opens anyway, and you can do it before you press Run."; else iphone_find "$sdk"; fi
}
# Who signs: what was chosen in Xcode for this app, else what was used last, else the one team this Mac has.
TEAM=""
PBX=ios/kaibo.xcodeproj/project.pbxproj
team() {
  local all
  TEAM=$(sed -n 's/.*DEVELOPMENT_TEAM = "\{0,1\}\([A-Z0-9]\{10\}\)"\{0,1\};.*/\1/p' $PBX 2>/dev/null | head -1) || true
  [ -n "$TEAM" ] || TEAM=$(cat "$MINE/team" 2>/dev/null) || true
  if [ -z "$TEAM" ]; then
    # the certificates name it (OU), and so does Xcode's own list of accounts
    all=$( { security find-certificate -a -c "Apple Development" -p 2>/dev/null | node -e '
        const { X509Certificate } = require("crypto"), pem = require("fs").readFileSync(0, "utf8").match(/-----BEGIN[^]*?END CERTIFICATE-----/g) ?? [];
        for (const p of pem) { const c = new X509Certificate(p), ou = /^OU=([A-Z0-9]{10})$/m.exec(c.subject); if (ou && new Date(c.validTo) > new Date()) console.log(ou[1]); }'
      { defaults read com.apple.dt.Xcode IDEProvisioningTeamByIdentifier; defaults read com.apple.dt.Xcode IDEProvisioningTeams; } 2>/dev/null | sed -n 's/.*teamID = "\{0,1\}\([A-Z0-9]\{10\}\)"\{0,1\};.*/\1/p'; } | sort -u) || true
    TEAM=$(head -1 <<< "$all")
    if [ "$(grep -c . <<< "$all")" -gt 1 ] && [ -t 0 ]; then
      say "Your Mac has more than one Apple team. Which one signs kaibo?"
      select TEAM in $all; do [ -z "$TEAM" ] || break; done
    fi
  fi
  if [ -n "$TEAM" ]; then mkdir -p "$MINE"; echo "$TEAM" > "$MINE/team"; fi
}
# The team into the project, where Xcode shows it. One that is there already stays.
team_in() {
  [ -n "$TEAM" ] || return 0
  TEAM="$TEAM" PBX="$PBX" node -e 'const fs = require("fs"), f = process.env.PBX; let s = fs.readFileSync(f, "utf8"); if (!/DEVELOPMENT_TEAM = "?[A-Z0-9]{10}/.test(s)) { s = s.replace(/^(\s*)PRODUCT_BUNDLE_IDENTIFIER = .*$/gm, (l, i) => `${i}DEVELOPMENT_TEAM = ${process.env.TEAM};\n${l}`); fs.writeFileSync(f, s); }'
}

iphone_find() {
  local list line dev ios id
  list=$(mktemp); xcrun devicectl list devices --json-output "$list" >/dev/null 2>&1 || true
  # connected for the first time: ask for trust from here
  id=$(LIST="$list" node -e 'let d = []; try { d = JSON.parse(require("fs").readFileSync(process.env.LIST, "utf8")).result.devices } catch {}
    const x = d.find((x) => x.connectionProperties?.pairingState === "unpaired" && x.connectionProperties?.transportType === "wired"); if (x) console.log(x.identifier ?? x.hardwareProperties?.udid ?? "")')
  if [ -n "$id" ]; then
    say "This iPhone and this Mac do not know each other yet. Look at the iPhone: unlock it, tap Trust, type its code."
    xcrun devicectl manage pair --device "$id" >/dev/null 2>&1 || true
    xcrun devicectl list devices --json-output "$list" >/dev/null 2>&1 || true
  fi
  # one line: udid, developer mode, iOS version, name; nothing when no iPhone is reachable
  line=$(LIST="$list" node -e '
    let d = []; try { d = JSON.parse(require("fs").readFileSync(process.env.LIST, "utf8")).result.devices } catch {}
    const near = d.filter((x) => /iPhone|iPad/.test(x.hardwareProperties?.deviceType ?? "") && x.hardwareProperties?.reality !== "virtual" && x.hardwareProperties?.udid && x.connectionProperties?.tunnelState !== "unavailable" && x.connectionProperties?.pairingState !== "unpaired");
    near.sort((a, b) => Number(b.connectionProperties?.transportType === "wired") - Number(a.connectionProperties?.transportType === "wired"));
    const x = near[0]; if (x) console.log([x.hardwareProperties.udid, x.deviceProperties?.developerModeStatus ?? "unknown", x.deviceProperties?.osVersionNumber ?? "0", x.deviceProperties?.name ?? "iPhone"].join("\t"))')
  rm -f "$list"
  [ -n "$line" ] || stop "no iPhone found. Connect it to this Mac with the cable and unlock it. If the iPhone asks \"Trust This Computer?\", tap Trust and type its code. Then run this again."
  UDID=$(printf '%s' "$line" | cut -f1); dev=$(printf '%s' "$line" | cut -f2); ios=$(printf '%s' "$line" | cut -f3); PHONE=$(printf '%s' "$line" | cut -f4)
  [ "$ios" = 0 ] || at_least "$IOS_MIN" "$ios" || stop "$PHONE has iOS $ios; the app needs $IOS_MIN or later. On the iPhone: Settings > General > Software Update."
  [ "$ios" = 0 ] || [ -z "$1" ] || [ "${ios%%.*}" -le "${1%%.*}" ] || stop "$PHONE has iOS $ios and this Xcode knows only up to iOS $1. Update Xcode: App Store > Updates > Xcode > Update."
  [ "$dev" != disabled ] || stop "Developer Mode is off on $PHONE. On the iPhone: Settings > Privacy & Security > Developer Mode (near the bottom, under Security) > switch it on > Restart. After the restart: swipe up, tap Enable, type the phone's code. Then run this again."
  ok "$PHONE, iOS $ios"
}
# Xcode keeps the 7-day permission it already has: put ours aside, so that every build starts seven new days.
fresh_permission() {
  local f
  for f in "$HOME/Library/Developer/Xcode/UserData/Provisioning Profiles"/*.mobileprovision "$HOME/Library/MobileDevice/Provisioning Profiles"/*.mobileprovision; do
    [ -f "$f" ] || continue
    if grep -q "\.$KAIBO_IOS_ID<" <<< "$(security cms -D -i "$f" 2>/dev/null)"; then mkdir -p "$OUT/old"; mv "$f" "$OUT/old/"; fi
  done
}
iphone_why() {
  local log; log=$(cat "$OUT/xcodebuild.log" 2>/dev/null || true)
  case "$log" in
    *"iOS "[0-9]*" is not installed"*) stop "Xcode has no iOS part yet. In Xcode: Settings > Components > iOS > Get. Wait until it is done, then run this again." ;;
    *"maximum number of apps"*) stop "this iPhone already has 3 apps from a free Apple ID, the most Apple allows. Delete one of them from the iPhone, then run this again." ;;
    *"maximum App ID limit"*) stop "your Apple ID has made 10 app names in 7 days, the most Apple allows for free. Try again in a few days." ;;
    *"No Account for Team"*|*"No signing certificate"*|*"requires a development team"*|*"No Accounts"*) rm -f "$MINE/team"; stop "Xcode did not find your account for signing. In Xcode: Settings > Accounts > your Apple ID (sign in again if it asks). Then run ./scripts/phone.sh xcode, click kaibo at the top left > Signing & Capabilities > Team > your name (Personal Team), and run this again." ;;
    *"cannot be registered to your development team"*) rm -rf "$MINE/iphone-name" ios; stop "Apple did not accept the app's name, so a new one is made. Run this again." ;;
  esac
  grep -E "(^|[ :])error:" <<< "$log" | sort -u | head -8 || true
  stop "the build did not finish. Send Claude the lines above, and the file $OUT/xcodebuild.log if they do not help."
}
# A long step with its own log: a sign of life every half minute.
waiting() {
  local log=$1 pid n=0; shift
  low "$@" > "$log" 2>&1 & pid=$!
  trap 'kill $pid 2>/dev/null; exit 130' INT TERM
  while kill -0 $pid 2>/dev/null; do
    sleep "${PHONE_WAIT:-10}"; n=$((n + 1))
    if [ $((n % 3)) = 0 ]; then printf '\r  ... %s min' $((n / 6)); fi
  done
  printf '\n'; trap - INT TERM
  wait $pid
}
iphone() {
  local app="$OUT/xcode/Build/Products/Release-iphoneos/kaibo.app" until try
  app_id; iphone_check; free_gb 15; settings; parts; project ios iPhone; team_in; fresh_permission
  rm -rf "$app"
  say "Building for $PHONE. It takes 15 to 40 minutes. Leave the cable in and the iPhone unlocked. If the Mac asks for your password (codesign): type it and click Always Allow."
  # Xcode itself, always with leave to ask Apple for a new 7-day permission (Expo's own command asks only the first time)
  waiting "$OUT/xcodebuild.log" xcodebuild -workspace ios/kaibo.xcworkspace -scheme kaibo -configuration Release -destination "id=$UDID" -derivedDataPath "$OUT/xcode" \
    -allowProvisioningUpdates -allowProvisioningDeviceRegistration COMPILER_INDEX_STORE_ENABLE=NO build || iphone_why
  [ -d "$app" ] || iphone_why
  for try in 1 2 3 4 5 6; do
    if xcrun devicectl device install app --device "$UDID" "$app" > "$OUT/install.log" 2>&1; then break; fi
    case "$(cat "$OUT/install.log")" in *"maximum number of"*) stop "this iPhone already has 3 apps from a free Apple ID, the most Apple allows. Delete one of them from the iPhone, then run this again." ;; esac
    [ "$try" != 6 ] || stop "the app is built but did not get onto $PHONE. Unlock it, keep the cable in, and run this again (it is quick now)."
    [ "$try" != 1 ] || say "The app is ready. Please unlock $PHONE and keep it unlocked."
    sleep "${PHONE_WAIT:-10}"
  done
  echo "  (space: this build used $(used "$OUT/xcode" ios node_modules) GB; the part that is not needed any more is removed now)"
  rm -rf "$OUT/xcode/Build/Intermediates.noindex" "$OUT/xcode/ModuleCache.noindex" "$OUT/xcode/SDKStatCaches.noindex" "$OUT/xcode/Logs"
  until=$(security cms -D -i "$app/embedded.mobileprovision" 2>/dev/null | plutil -extract ExpirationDate raw - 2>/dev/null) || true
  # (its own line: the Mac's old bash misreads quotes inside a default value)
  if [ -n "$until" ]; then until=$(node -p 'new Date(process.argv[1]).toLocaleString([], { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })' "$until"); fi
  say "Done: kaibo is on $PHONE. It opens without the Mac until ${until:-7 days from now}. To renew it, run this same command again before then."
  say "Only the first time, if the iPhone says \"Untrusted Developer\": tap Cancel. Then Settings > General > VPN & Device Management > under Developer App tap your Apple ID > Trust (or Allow & Restart). The iPhone needs internet for this."
}
xcode() {
  app_id; iphone_check open; free_gb 15; settings; parts; project ios iPhone; team_in; fresh_permission
  open ios/kaibo.xcworkspace
  say "Xcode opens with kaibo. Wait until it is quiet at the top, then:"
  [ -n "$TEAM" ] || echo "  0. Click kaibo at the top left > Signing & Capabilities > Team > your name (Personal Team)."
  echo "  1. At the top, beside \"kaibo\", click the device and choose your iPhone (cable in, unlocked)."
  echo "  2. Press Run (the triangle, or Cmd R). The first time takes 15 to 40 minutes."
  echo "  3. If the iPhone says \"Untrusted Developer\": Cancel, then Settings > General > VPN & Device Management > your Apple ID > Trust."
  echo "  4. Open kaibo on the iPhone. It works without the Mac, for 7 days; then press Run again."
  say "Not while the US market is open: kaibo works on this Mac. What you choose in Xcode stays when you run this again."
}

# --- Android --------------------------------------------------------------------------------------------------------
android_check() {
  local studio v sdk=""
  studio=$(for d in "/Applications/Android Studio.app" "$HOME/Applications/Android Studio.app"; do [ ! -d "$d" ] || echo "$d"; done | head -1)
  [ -n "$studio" ] || ! command -v mdfind >/dev/null || studio=$(mdfind "kMDItemCFBundleIdentifier == 'com.google.android.studio'" | head -1) || true
  # Android Studio's own Java and SDK: nothing has to be set in Terminal
  if [ -n "$studio" ] && [ -x "$studio/Contents/jbr/Contents/Home/bin/java" ]; then export JAVA_HOME="$studio/Contents/jbr/Contents/Home"; fi
  [ -n "${JAVA_HOME:-}" ] && [ -x "$JAVA_HOME/bin/java" ] || stop "Android Studio was not found. Get it from https://developer.android.com/studio, open it once and follow its first steps, then run this again."
  v=$("$JAVA_HOME/bin/java" -version 2>&1 | sed -n 's/.*version "\([0-9]*\).*/\1/p' | head -1) || true
  [ "${v:-0}" -ge "$JDK_MIN" ] || stop "Android Studio's Java is ${v:-unknown}; this needs $JDK_MIN or later. In Android Studio: menu Android Studio > Check for Updates > Update."
  ok "Java $v"
  for d in "${ANDROID_HOME:-}" "$(sed -n 's/.*key="android.sdk.path" value="\([^"]*\)".*/\1/p' "$HOME/Library/Application Support/Google/"AndroidStudio*/options/other.xml 2>/dev/null | tail -1)" "$HOME/Library/Android/sdk"; do
    if [ -n "$d" ] && [ -d "$d/platform-tools" ]; then sdk=$d; break; fi
  done
  [ -n "$sdk" ] || stop "the Android SDK was not found. In Android Studio: Settings > Languages & Frameworks > Android SDK > SDK Tools > tick Android SDK Platform-Tools > Apply. Then run this again."
  export ANDROID_HOME="$sdk"
  # with the licence accepted the build fetches the exact parts by itself; without it, only Android Studio can
  [ -f "$sdk/licenses/android-sdk-license" ] || stop "the Android licence is not accepted yet. In Android Studio: Settings > Languages & Frameworks > Android SDK > SDK Platforms > tick API level $API (Android 17) > Apply > Accept. Then run this again."
  if ls -d "$sdk/platforms/android-$API"* >/dev/null 2>&1; then ok "Android SDK, API $API"; else ok "Android SDK (API $API and its tools are fetched during the first build, about 3 GB)"; fi
}
# The key says that a newer app file comes from the same person. Made once, on this Mac, outside this folder.
android_key() {
  if [ ! -f "$KEYS/kaibo.jks" ]; then
    (umask 077; mkdir -p "$KEYS"; node -p 'require("crypto").randomBytes(24).toString("base64url")' > "$KEYS/password.txt")
    "$JAVA_HOME/bin/keytool" -genkeypair -storetype PKCS12 -keystore "$KEYS/kaibo.jks" -alias kaibo -keyalg RSA -keysize 2048 -validity 10000 -storepass:file "$KEYS/password.txt" -dname "CN=kaibo" >/dev/null 2>&1 \
      || { rm -f "$KEYS/kaibo.jks" "$KEYS/password.txt"; stop "the key could not be made. Send this line to Claude."; }
    chmod 600 "$KEYS"/*
    say "Made your key in $KEYS. Keep that folder (it is in your Time Machine backup if you use one) and show it to nobody. Without it a newer kaibo cannot replace the one on the phone: you would have to delete that one first."
  fi
}
# Her key signs in the project itself, so an app made in Android Studio and one made here replace each other.
key_in() {
  KEYS="$KEYS" node -e 'const fs = require("fs"), f = "android/app/build.gradle", k = process.env.KEYS; let s = fs.readFileSync(f, "utf8"); if (s.includes("kaibo.jks")) process.exit(0);
    const old = /storeFile file\(.debug\.keystore.\)\s+storePassword .android.\s+keyAlias .androiddebugkey.\s+keyPassword .android./; if (!old.test(s)) process.exit(1);
    const pw = `new File("${k}/password.txt").text.trim()`; fs.writeFileSync(f, s.replace(old, `storeFile new File("${k}/kaibo.jks")\n            storePassword ${pw}\n            keyAlias "kaibo"\n            keyPassword ${pw}`));' \
    || stop "the Android project looks different than expected. Send this line to Claude."
  printf 'sdk.dir=%s\n' "$ANDROID_HOME" > android/local.properties
}
android() {
  local tools adb seen phones abi=arm64-v8a apk="$OUT/kaibo.apk"
  android_check
  adb="$ANDROID_HOME/platform-tools/adb"
  seen=$("$adb" devices 2>/dev/null) || true
  phones=$(awk 'NR > 1 && $2 == "device" { print $1 }' <<< "$seen")
  # asked before the long build, not after it
  if [ -z "$phones" ] && awk 'NR > 1 && $2 == "unauthorized" { f = 1 } END { exit !f }' <<< "$seen"; then
    stop "the Android phone is connected but does not trust this Mac yet. Unlock it: it asks \"Allow USB debugging?\"; tick \"Always allow from this computer\" and tap Allow. If it does not ask, pull the cable out and put it in again. Then run this again. (Only want the app file? Run this without the phone.)"
  fi
  if [ -n "$phones" ]; then ok "Android phone connected"; else ok "no Android phone connected: you get the app as a file"; fi
  free_gb 20; settings; parts; project android Android; android_key; key_in
  if [ -n "$phones" ]; then abi=$("$adb" -s "$(echo "$phones" | head -1)" shell getprop ro.product.cpu.abi 2>/dev/null | tr -d '\r') || true; fi
  say "Building the Android app. It takes 15 to 40 minutes."
  (cd android && low ./gradlew --no-daemon --max-workers=2 --console=plain -PreactNativeArchitectures="${abi:-arm64-v8a}" :app:assembleRelease) \
    || stop "the build did not finish. Send Claude the last 30 lines above."
  echo "  (space: this build used $(used android node_modules) GB here, and $(used "$HOME/.gradle" "$ANDROID_HOME/ndk" "$ANDROID_HOME/platforms/android-$API"* "$ANDROID_HOME/build-tools" "$ANDROID_HOME/cmake") GB in Android's own folders)"
  tools=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1) || true
  cp android/app/build/outputs/apk/release/app-release.apk "$apk"
  "$tools/apksigner" verify "$apk" || stop "the app file is not signed correctly. Send this line to Claude."
  rm -rf android/build android/app/build android/app/.cxx android/.gradle; find node_modules -type d \( -path '*/android/build' -o -path '*/android/.cxx' \) -prune -exec rm -rf {} + 2>/dev/null || true
  mkdir -p "$HOME/Downloads"; cp "$apk" "$HOME/Downloads/kaibo.apk"
  if [ -n "$phones" ]; then
    for p in $phones; do
      "$adb" -s "$p" install -r "$apk" || stop "the app is built but did not get onto the Android phone. Unlock it, allow the install if it asks, and run this again (it is quicker now). If the lines above say UPDATE_INCOMPATIBLE: delete the kaibo that is on the phone first. The app file is also in Downloads: kaibo.apk."
      say "Done: kaibo is on the connected Android phone. Open it there. It does not run out."
    done
  else
    say "Done: the app file is in Downloads: kaibo.apk. Put it into your Google Drive, open Drive on the Android phone, tap it there, and allow the install when it asks (Gmail does not send such a file). It does not run out."
  fi
}

studio() {
  android_check; free_gb 20; settings; parts; project android Android; android_key; key_in
  if pgrep -f "Android Studio.app/Contents/MacOS/studio" >/dev/null 2>&1; then stop "Android Studio is open. Quit it (Cmd Q) and run this again: it has to start from here to find the right Node."; fi
  # started from here it takes this Java, SDK and Node with it; from the Dock it would take the Mac's own Node
  nohup "${JAVA_HOME%/Contents/jbr/Contents/Home}/Contents/MacOS/studio" "$PWD/android" >/dev/null 2>&1 &
  say "Android Studio opens with kaibo. Wait until the line at the bottom is quiet (the first time 10 minutes or more), then:"
  echo "  1. Menu Build > Select Build Variant: beside :app choose release. Only then does the app open without the Mac."
  echo "  2. At the top choose your phone (cable in, USB debugging on, Allow tapped on the phone)."
  echo "  3. Press Run (the triangle). The first time takes 15 to 40 minutes."
  echo "  4. Open kaibo on the phone. It does not run out."
  say "Not while the US market is open: kaibo works on this Mac. What you choose in Android Studio stays when you run this again."
}

# --- Expo Go, the other way -----------------------------------------------------------------------------------------
EAS="npx --yes eas-cli@28.5.0"
link() {
  ID="$1" node -e 'const fs = require("fs"), d = JSON.parse(fs.readFileSync("app.json")), e = d.expo, id = process.env.ID;
    e.extra = { ...e.extra, eas: { ...e.extra?.eas, projectId: id } }; e.updates = { ...e.updates, url: `https://u.expo.dev/${id}` };
    fs.writeFileSync("app.json", JSON.stringify(d, null, 2) + "\n")'
}
project_id() { node -p 'require("./app.json").expo.extra?.eas?.projectId ?? ""'; }
expo_publish() {
  local id sdk
  $EAS whoami >/dev/null 2>&1 || { say "Sign in to your free Expo account:"; $EAS login; }
  # the project's name at Expo is kept beside app.json (.expo-link, not in git), so a newer version of the code finds it again
  if [ -f .expo-link ]; then link "$(cat .expo-link)"; fi
  [ -n "$(project_id)" ] || { say "Making the project 'kaibo' in your Expo account:"; $EAS init; }
  id=$(project_id); [ -n "$id" ] || stop "Expo gave no project. Send the lines above to Claude."
  link "$id"; echo "$id" > .expo-link
  grep '^EXPO_PUBLIC_[A-Z_]*=.' .env > .expo-settings   # removed at the end (ending)
  $EAS env:push preview --path .expo-settings --force
  $EAS update --channel phone --environment preview --message kaibo --non-interactive
  sdk=$(node -p 'require("expo/package.json").version.split(".")[0]')
  say "Published. Open this page on the Mac and scan its square code with the phone:"
  echo "https://qr.expo.dev/eas-update?slug=exp&projectId=$id&runtimeVersion=exposdk:$sdk.0.0&channel=phone"
}

# The newest code. While the phone app has a branch of its own it comes from there, afterwards from main. What the scripts
# wrote into this copy is thrown away; .env, the keys and the app's name are kept.
update() {
  local b=team/mobile/ios-all top; top=$(git rev-parse --show-toplevel)
  git -C "$top" fetch -q --prune origin || stop "GitHub did not answer. Check the internet connection and run this again."
  git -C "$top" rev-parse -q --verify "refs/remotes/origin/$b" >/dev/null || b=main
  git -C "$top" checkout -q -f -B "$b" "origin/$b"
  say "This is the newest kaibo for the phones now ($(git -C "$top" log -1 --format='%h, %cd' --date=format:'%d %b %H:%M'), from $b)."
  exit 0
}

# Expo's commands expect this folder and stop without it on a Mac that never used Expo
mkdir -p "$OUT" "$HOME/.expo"
case "${1:-}" in
  iphone) own_folder; node_ok; quiet_hours; iphone ;;
  android) own_folder; node_ok; quiet_hours; android ;;
  xcode) own_folder; node_ok; quiet_hours; xcode ;;
  studio) own_folder; node_ok; quiet_hours; studio ;;
  update) own_folder; update ;;
  check) node_ok; (free_gb 15) || true; (app_id; iphone_check) || true; (android_check) || true ;;
  expo-try)
    own_folder; node_ok; settings; parts
    # an iPhone's Expo Go opens only what the same account runs
    npx expo whoami >/dev/null 2>&1 || { say "Sign in to your free Expo account (the same one as in Expo Go):"; npx expo login; }
    say "Open the camera (iPhone) or Expo Go (Android) and scan the square code below. Leave this window open."
    npx expo start ;;
  expo-publish) own_folder; node_ok; settings; parts; expo_publish ;;
  *) SAID=1; sed -n '2,9p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
