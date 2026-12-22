#!/usr/bin/env bash
# Puts the kaibo app on the owner's own phones, built on her Mac with Xcode and Android Studio (README.md, "For you").
# No store, no Expo account, nothing paid. It never touches the engine, its folder or the database.
#   ./scripts/phone.sh iphone    builds the app and installs it on the connected iPhone; again after 7 days to renew it
#   ./scripts/phone.sh android   builds an app file for Android and installs it on the connected phone, if there is one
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
stop() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
# at_least 26.4 26.2 -> no
at_least() { [ "$(printf '%s\n%s\n' "$1" "$2" | sort -t. -k1,1n -k2,2n -k3,3n | head -1)" = "$1" ]; }
# Behind everything else on this Mac: the engine runs here too.
low() { if command -v taskpolicy >/dev/null; then taskpolicy -c utility nice -n 15 "$@"; else nice -n 15 "$@"; fi; }

own_folder() {
  local main; main=$(cd "$HOME/Projects/kaibot" 2>/dev/null && pwd -P || true)
  case "$HERE/" in */kaibot-runner/*) stop "this is the engine's folder. Use the copy for the phones: ~/Projects/kaibo-phone (README.md)." ;; esac
  [ -z "$main" ] || case "$HERE/" in "$main"/*) stop "this is the engine's folder. Use the copy for the phones: ~/Projects/kaibo-phone (README.md)." ;; esac
}
# A build takes the Mac for a while: never while the US market is open, nor in the hour before.
quiet_hours() {
  node -e '
    const src = require("fs").readFileSync("../web/src/lib/nyse.ts", "utf8"), off = src.slice(src.indexOf("HOLIDAYS"), src.indexOf("]);")).match(/\d{4}-\d\d-\d\d/g);
    const now = process.env.PHONE_NOW ? new Date(process.env.PHONE_NOW) : new Date(), day = now.toISOString().slice(0, 10), min = now.getUTCHours() * 60 + now.getUTCMinutes();
    if ([0, 6].includes(now.getUTCDay()) || off.includes(day) || min < 13 * 60 || min >= 21 * 60 + 30) process.exit(0);
    const at = (h, m) => new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate(), h, m)).toTimeString().slice(0, 5);
    console.error(`\nStopped: the US market is open or opens soon, and kaibo works on this Mac. Build before ${at(13, 0)} or after ${at(21, 30)} today, or at the weekend.`);
    process.exit(1);'
}
free_gb() {
  local gb; gb=$(df -Pk . | awk 'NR==2 { print int($4 / 1048576) }')
  [ "$gb" -ge "$1" ] || stop "this Mac has $gb GB free and the build needs about $1. Empty the Bin or remove something big, then run this again."
  ok "disk: $gb GB free"
}
node_ok() {
  command -v node >/dev/null || stop "Node is not installed. Get the LTS version from https://nodejs.org, install it, open a new Terminal window and run this again."
  node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit((a === 22 && b >= 13) || (a === 24 && b >= 3) || a >= 26 ? 0 : 1)' \
    || stop "Node is $(node -v); this needs 22.13 or later, 24.3 or later, or 26. Get the LTS version from https://nodejs.org, then run this again."
  ok "Node $(node -v)"
}
parts() {
  if [ ! -d node_modules ] || [ ! node_modules -nt package-lock.json ]; then
    say "Getting the app's parts (a few minutes the first time) ..."
    low npm ci --no-audit --no-fund; touch node_modules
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
  ok "settings of your own kaibo"
}
# The generated project (ios/ or android/, not in git) is made again only when what it is made from has changed.
project() {
  local sum; sum=$({ cat app.json app.config.js package-lock.json assets/*.png; echo "${KAIBO_IOS_ID:-}"; } | shasum | cut -c1-40)
  if [ ! -d "$1" ] || [ "$(cat "$OUT/$1.sum" 2>/dev/null)" != "$sum" ]; then
    say "Preparing the $2 project ..."
    rm -rf "./$1"
    npx expo prebuild --platform "$1" --no-install
    if [ "$1" = ios ]; then (cd ios && low pod install); fi
    echo "$sum" > "$OUT/$1.sum"
  fi
}

# --- iPhone ---------------------------------------------------------------------------------------------------------
UDID="" PHONE=""
# The app's name at Apple belongs to whoever registers it first, in the whole world: one of this Mac's own, made once.
app_id() {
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
  grep -q "Apple Development" <<< "$(security find-identity -v -p codesigning 2>/dev/null)" || stop "Xcode has no signing certificate for you yet. In Xcode: menu Xcode > Settings > Accounts (it may say Apple Accounts). If your Apple ID is not in the list: + > Apple ID, and sign in. Then select it > Manage Certificates > + (bottom left) > Apple Development > Done. Run this again."
  ok "signing certificate"
  sdk=$(xcrun --sdk iphoneos --show-sdk-version 2>/dev/null) || true
  iphone_find "$sdk"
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
  local log; log=$(cat .expo/xcodebuild.log .expo/xcodebuild-error.log 2>/dev/null || true)
  case "$log" in
    *"is not installed"*) stop "Xcode has no iOS part yet. In Xcode: Settings > Components > iOS > Get. Wait until it is done, then run this again." ;;
    *"maximum number of apps"*) stop "this iPhone already has 3 apps from a free Apple ID, the most Apple allows. Delete one of them from the iPhone, then run this again." ;;
    *"maximum App ID limit"*) stop "your Apple ID has made 10 app names in 7 days, the most Apple allows for free. Try again in a few days." ;;
    *"No Account for Team"*|*"No signing certificate"*|*"requires a development team"*) stop "Xcode did not find your account for signing. In Xcode: Settings > Accounts > your Apple ID (sign in again if it asks). Then: open ios/kaibo.xcworkspace > click kaibo at the top left > Signing & Capabilities > Team > your name (Personal Team). Run this again." ;;
    *"cannot be registered to your development team"*) rm -f "$MINE/iphone-name"; stop "Apple did not accept the app's name, so a new one is made. Run this again." ;;
  esac
  stop "the build did not finish. Send Claude the last lines above, and the file $HERE/.expo/xcodebuild.log if it is there."
}
iphone() {
  local app until try
  app_id; iphone_check; free_gb 15; settings; parts; project ios iPhone
  fresh_permission
  rm -rf "$OUT/iphone"
  say "Building and installing on $PHONE. The first time takes 15 to 40 minutes, later a few. Leave the cable in and the iPhone unlocked. If the Mac asks for your password (codesign): type it and click Always Allow."
  low npx expo run:ios --device "$UDID" --configuration Release --no-bundler --no-install --output "$OUT/iphone" || true
  app=$(find "$OUT/iphone" -maxdepth 1 -name '*.app' 2>/dev/null | head -1) || true
  [ -n "$app" ] || iphone_why
  # the first start is refused until the owner trusts her own Apple ID, so ask the phone itself whether the app is there
  for try in 1 2 3 4 5 6; do
    if xcrun devicectl device install app --device "$UDID" "$app" >/dev/null 2>&1; then break; fi
    [ "$try" != 6 ] || stop "the app is built but did not get onto $PHONE. Unlock it, keep the cable in, and run this again (it is quick now)."
    [ "$try" != 1 ] || say "The app is ready. Please unlock $PHONE and keep it unlocked."
    sleep "${PHONE_WAIT:-10}"
  done
  until=$(security cms -D -i "$app/embedded.mobileprovision" 2>/dev/null | plutil -extract ExpirationDate raw - 2>/dev/null) || true
  # (its own line: the Mac's old bash misreads quotes inside a default value)
  if [ -n "$until" ]; then until=$(node -p 'new Date(process.argv[1]).toLocaleString([], { weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit" })' "$until"); fi
  say "Done: kaibo is on $PHONE. It opens without the Mac until ${until:-7 days from now}. To renew it, run this same command again before then."
  say "Only the first time, if the iPhone says \"Untrusted Developer\": tap Cancel. Then Settings > General > VPN & Device Management > under Developer App tap your Apple ID > Trust (or Allow & Restart). The iPhone needs internet for this."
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
android() {
  local tools adb phones abi=arm64-v8a apk="$OUT/kaibo.apk"
  android_check; free_gb 15; settings; parts; project android Android
  adb="$ANDROID_HOME/platform-tools/adb"
  phones=$("$adb" devices 2>/dev/null | awk 'NR > 1 && $2 == "device" { print $1 }')
  if [ -n "$phones" ]; then abi=$("$adb" -s "$(echo "$phones" | head -1)" shell getprop ro.product.cpu.abi 2>/dev/null | tr -d '\r'); fi
  say "Building the Android app. The first time takes 15 to 40 minutes, later a few."
  (cd android && low ./gradlew --no-daemon --max-workers=2 --console=plain -PreactNativeArchitectures="${abi:-arm64-v8a}" :app:assembleRelease) \
    || stop "the build did not finish. Send Claude the last 30 lines above."
  android_key
  tools=$(ls -d "$ANDROID_HOME"/build-tools/* | sort -V | tail -1) || true
  "$tools/apksigner" sign --ks "$KEYS/kaibo.jks" --ks-key-alias kaibo --ks-pass "file:$KEYS/password.txt" --out "$apk" android/app/build/outputs/apk/release/app-release.apk
  "$tools/apksigner" verify "$apk" || stop "the app file is not signed correctly. Send this line to Claude."
  mkdir -p "$HOME/Downloads"; cp "$apk" "$HOME/Downloads/kaibo.apk"
  if [ -n "$phones" ]; then
    for p in $phones; do "$adb" -s "$p" install -r "$apk" && say "Done: kaibo is on the connected Android phone. It does not run out."; done
  else
    say "Done: the app file is in Downloads: kaibo.apk. Send it to the Android phone (e-mail, Drive or a cable), tap it there, and allow the install when it asks. It does not run out."
  fi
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
  grep '^EXPO_PUBLIC_[A-Z_]*=.' .env > .expo-settings; trap 'rm -f .expo-settings' EXIT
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

mkdir -p "$OUT"
case "${1:-}" in
  iphone) own_folder; node_ok; quiet_hours; iphone ;;
  android) own_folder; node_ok; quiet_hours; android ;;
  update) own_folder; update ;;
  check) node_ok; (app_id; iphone_check) || true; (android_check) || true ;;
  expo-try)
    own_folder; node_ok; settings; parts
    # an iPhone's Expo Go opens only what the same account runs
    npx expo whoami >/dev/null 2>&1 || { say "Sign in to your free Expo account (the same one as in Expo Go):"; npx expo login; }
    say "Open the camera (iPhone) or Expo Go (Android) and scan the square code below. Leave this window open."
    npx expo start ;;
  expo-publish) own_folder; node_ok; settings; parts; expo_publish ;;
  *) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
