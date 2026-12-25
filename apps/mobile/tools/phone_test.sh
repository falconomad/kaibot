#!/usr/bin/env bash
# DEV ONLY: rehearses scripts/phone.sh with stand-ins for the Mac's tools; nothing is built. bash tools/phone_test.sh
set -uo pipefail
unset ANDROID_HOME ANDROID_SDK_ROOT EXPO_PUBLIC_WEB_URL   # GitHub's machines have a real Android SDK: never that one
cd "$(dirname "$0")/.."
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
fails=0 B="$T/bin" S="$T/home/Library/Android/sdk" A="$T/home/Projects/kaibo-phone/apps/mobile"
mkdir -p "$B" "$A" "$A/../web/src/lib" "$S/platform-tools" "$S/licenses" "$S/build-tools/37.0.0" "$T/jbr/bin"
cp -r scripts app.json app.config.js phone.defaults package.json package-lock.json assets "$A/"; cp ../web/src/lib/nyse.ts "$A/../web/src/lib/"
mkdir "$A/node_modules"; touch "$A/node_modules"
fake() { { echo '#!/bin/bash'; cat; } > "$1"; chmod +x "$1"; }
fake "$B/uname" <<< 'echo Darwin'
fake "$B/xcode-select" <<< 'echo /Applications/Xcode.app/Contents/Developer'
fake "$B/pod" <<< '[ "$1" != install ] || [ -z "${POD_NO:-}" ] || exit 1; echo 1.16.2'
fake "$B/sleep" <<< ':'
fake "$B/plutil" <<< 'echo 2026-12-30T10:00:00Z'
fake "$B/open" <<< 'echo "open $*" >> "$LOG"'
fake "$B/pgrep" <<< '[ -n "${STUDIO_OPEN:-}" ]'
fake "$B/defaults" <<< '[ -z "$PREFS" ] || echo "teamID = $PREFS;"'
fake "$B/xcodebuild" <<'E2'
case "$1" in
  -version) echo "Xcode $XC" ;;
  -workspace) echo "xcodebuild $*" >> "$LOG"; if [ -n "${BUILD_SAYS:-}" ]; then echo "error: $BUILD_SAYS"; exit 65; fi
    while [ $# -gt 0 ]; do [ "$1" != -derivedDataPath ] || mkdir -p "$2/Build/Products/Release-iphoneos/kaibo.app"; shift; done ;;
esac
E2
fake "$B/df" <<< 'echo h; echo "x 1 1 $((GB * 1048576)) 1% /"'
openssl req -x509 -newkey rsa:2048 -nodes -keyout /dev/null -days 9 -subj "/UID=U/CN=Apple Development: x (ABC)/OU=TEAM123456/O=x/C=DE" -out "$T/cert.pem" 2>/dev/null
fake "$B/security" <<< 'case "$1" in find-certificate) [ -z "$CERT" ] || cat "$CERTFILE";; cms) cat "$4" 2>/dev/null;; esac'
fake "$B/xcrun" <<'E2'
case "$*" in
  *show-sdk-version*) echo "$SDK" ;;
  *"manage pair"*) echo "PAIR" >> "$LOG" ;;
  *"list devices"*) while [ "$1" != --json-output ]; do shift; done; if grep -q PAIR "$LOG"; then printf '%s' "$PAIRED"; else printf '%s' "$DEVICES"; fi > "$2" ;;
  *"install app"*) echo "INSTALL $*" >> "$LOG"; [ "$(grep -c INSTALL "$LOG")" -gt "${LOCKED:-0}" ] ;;
esac
E2
fake "$B/npx" <<'E2'
echo "npx $* name=${KAIBO_IOS_ID:-}" >> "$LOG"
case "$*" in
  *prebuild*ios*) mkdir -p ios/kaibo.xcodeproj/xcshareddata/xcschemes
    printf '\t\tPRODUCT_BUNDLE_IDENTIFIER = "%s";\n' "$KAIBO_IOS_ID" "$KAIBO_IOS_ID" > ios/kaibo.xcodeproj/project.pbxproj
    printf '<LaunchAction\n      buildConfiguration = "Debug"\n' > ios/kaibo.xcodeproj/xcshareddata/xcschemes/kaibo.xcscheme ;;
  *prebuild*android*) mkdir -p android/app/build/outputs/apk/release; : > android/app/build/outputs/apk/release/app-release.apk
    printf "storeFile file('debug.keystore')\n storePassword 'android'\n keyAlias 'androiddebugkey'\n keyPassword 'android'\n" > android/app/build.gradle
    printf '#!/bin/bash\necho "gradlew $*" >> "$LOG"; mkdir -p app/build/outputs/apk/release; : > app/build/outputs/apk/release/app-release.apk\n' > android/gradlew; chmod +x android/gradlew ;;
esac
E2
fake "$S/platform-tools/adb" <<'E2'
case "$*" in devices) [ -z "${ADB_DEAD:-}" ] || exit 1; echo List; [ -z "$ADB" ] || printf '%s\t%s\n' "$ADB" "${ADB_STATE:-device}";; *getprop*) [ -z "${ADB_MUTE:-}" ] || exit 1; echo arm64-v8a;; *install*) echo "adb $*" >> "$LOG"; [ -z "${ADB_NO:-}" ];; esac
E2
fake "$S/build-tools/37.0.0/apksigner" <<< 'echo "apksigner $*" >> "$LOG"; while [ $# -gt 0 ]; do [ "$1" != --out ] || : > "$2"; shift; done'
fake "$T/jbr/bin/java" <<< 'echo "openjdk version \"${JV:-21}.0.4\"" >&2'
fake "$T/jbr/bin/keytool" <<< 'echo "keytool $*" >> "$LOG"; while [ $# -gt 0 ]; do [ "$1" != -keystore ] || : > "$2"; shift; done'
: > "$S/licenses/android-sdk-license"
dev() { # iOS version, Developer Mode, pairing
  echo "{\"result\":{\"devices\":[{\"identifier\":\"I-1\",\"hardwareProperties\":{\"udid\":\"U-1\",\"deviceType\":\"iPhone\",\"reality\":\"physical\"},\"deviceProperties\":{\"name\":\"My iPhone\",\"osVersionNumber\":\"$1\",\"developerModeStatus\":\"$2\"},\"connectionProperties\":{\"transportType\":\"wired\",\"pairingState\":\"${3:-paired}\",\"tunnelState\":\"connected\"}}]}}"
}
DEVICES=$(dev 26.2 enabled) PAIRED=$(dev 26.2 enabled)
export DEVICES PAIRED LOG="$T/log" HOME="$T/home" JAVA_HOME="$T/jbr" PATH="$B:$PATH" XC=26.4.1 SDK=26.4 CERT=1 PREFS="" CERTFILE="$T/cert.pem" PHONE_KEGS="$T/kegs" PHONE_LOCAL="$T/none" GB=200 ADB="" PHONE_NOW=2026-12-22T22:00:00Z
good() { echo "ok    $1"; }
bad() { echo "FAIL  $1"; fails=$((fails + 1)); }
# want "name" "words said or run" VAR=value ... command
want() {
  local name=$1 words=$2 out; shift 2; : > "$LOG"
  out=$(env "${@:1:$#-1}" "$A/scripts/phone.sh" "${@: -1}" 2>&1)
  if grep -qF -- "$words" <<< "$out$(cat "$LOG")"; then good "$name"; else bad "$name: no \"$words\" in:"; tail -4 <<< "$out"; fi
}
not() { if grep -qF -- "$2" "$LOG"; then bad "$1: \"$2\" was run"; else good "$1"; fi; }
want "iPhone: built, installed, with its last day" "Done: kaibo is on My iPhone. It opens without the Mac until Wednesday" X=1 iphone
want "a release build that needs no server" "-scheme kaibo -configuration Release -destination id=U-1" X=1 iphone
want "every build may ask Apple for a new permission" "-allowProvisioningUpdates" X=1 iphone
not "the project is made once" prebuild
NAME=$(cat "$HOME/.kaibo-phone/iphone-name"); if [[ $NAME =~ ^dev\.kaibo\.p[0-9a-f]{10}$ ]]; then good "an app name of her own"; else bad "app name: $NAME"; fi
if [ "$(grep -c "\"$NAME\"" "$A/ios/kaibo.xcodeproj/project.pbxproj")" = 2 ] && [ "$(cat "$HOME/.kaibo-phone/iphone-name")" = "$NAME" ]; then good "the same app name every time"; else bad "app name changed"; fi
if cmp -s "$A/.env" "$A/phone.defaults"; then good "the public settings come by themselves"; else bad "settings"; fi
P="$HOME/Library/MobileDevice/Provisioning Profiles"; mkdir -p "$P"; echo "<string>T1.$NAME</string>" > "$P/a.mobileprovision"; echo '<string>T1.dev.other.app</string>' > "$P/b.mobileprovision"
want "renewal" "Done:" X=1 iphone
if [ ! -f "$P/a.mobileprovision" ] && [ -f "$P/b.mobileprovision" ]; then good "renewal: only kaibo's own 7-day permission is put aside"; else bad "renewal: permissions"; fi
want "old Xcode" "Xcode is 26.2; this needs 26.4 or later" XC=26.2 iphone
want "Xcode 27 is newer than 26.4" "Done:" XC=27.0 SDK=27.0 iphone
want "Xcode 26.10 is newer than 26.4" "Done:" XC=26.10 iphone
PB="$A/ios/kaibo.xcodeproj/project.pbxproj"
if [ "$(grep -c 'DEVELOPMENT_TEAM = TEAM123456;' "$PB")" = 2 ]; then good "the team from her certificate is in the project"; else bad "team"; fi
if grep -q 'buildConfiguration = "Release"' "$A/ios/kaibo.xcodeproj/xcshareddata/xcschemes/kaibo.xcscheme"; then good "Run in Xcode makes the finished app"; else bad "scheme"; fi
if grep -q "NODE_BINARY=\"$(command -v node)\"" "$A/ios/.xcode.env.local"; then good "Xcode's own steps get the same Node"; else bad "xcode.env.local"; fi
rm -f "$HOME/.kaibo-phone/team"; sed -i.bak /DEVELOPMENT_TEAM/d "$PB"
want "Xcode knows no Apple ID" "Xcode does not know your Apple ID yet" CERT= iphone
want "the team from Xcode's accounts" "Apple team PREFS12345" CERT= PREFS=PREFS12345 iphone
want "xcode: opens the workspace" "open ios/kaibo.xcworkspace" X=1 xcode
want "xcode: the steps" "Press Run" X=1 xcode
want "xcode: no iPhone yet is fine" "open ios/kaibo.xcworkspace" DEVICES='{"result":{"devices":[]}}' xcode
want "xcode: not in market hours" "the US market is open" PHONE_NOW=2026-12-22T15:00:00Z xcode
sed -i.bak 's/DEVELOPMENT_TEAM = .*/DEVELOPMENT_TEAM = CHOSEN7890;/' "$PB"; mkdir -p "$A/ios/kaibo.xcodeproj/xcuserdata"; echo mine > "$A/ios/kaibo.xcodeproj/xcuserdata/choice"
want "her team in Xcode is kept" "Apple team CHOSEN7890" X=1 xcode
echo >> "$A/app.json"; want "a newer version makes the project again" "prebuild --platform ios" X=1 xcode
if grep -q CHOSEN7890 "$PB" && [ -f "$A/ios/kaibo.xcodeproj/xcuserdata/choice" ]; then good "... and her choices in Xcode are still there"; else bad "her choices are gone"; fi
want "no iPhone" "no iPhone found" DEVICES='{"result":{"devices":[]}}' iphone
want "a simulator is not an iPhone (Xcode 27 calls it simulated)" "no iPhone found" DEVICES='{"result":{"devices":[{"hardwareProperties":{"udid":"S-1","deviceType":"iPhone","reality":"simulated"},"deviceProperties":{"name":"Sim"},"connectionProperties":{"pairingState":"paired","tunnelState":"connected"}}]}}' iphone
want "connected for the first time" "tap Trust, type its code" DEVICES="$(dev 26.2 enabled unpaired)" iphone
want "... and goes on after it" "INSTALL" DEVICES="$(dev 26.2 enabled unpaired)" iphone
want "Developer Mode off" "Settings > Privacy & Security > Developer Mode" DEVICES="$(dev 26.2 disabled)" iphone
want "iPhone newer than Xcode" "this Xcode knows only up to iOS 26.4" DEVICES="$(dev 27.1 enabled)" iphone
want "old iPhone" "the app needs 16.4" DEVICES="$(dev 15.8 enabled)" iphone
want "little space" "has 6 GB free" GB=6 iphone
want "little space: how to make some" "rm -rf ~/Library/Developer/Xcode/DerivedData" GB=6 iphone
if [ -d "$HOME/.expo" ]; then good "Expo's folder is there before Expo runs"; else bad "~/.expo"; fi
want "the build says what it used" "GB; the part that is not needed" X=1 iphone
want "locked for a moment: asks and waits" "Please unlock My iPhone" LOCKED=2 iphone
want "... and then it is there" "Done:" LOCKED=2 iphone
want "locked for good" "did not get onto My iPhone" LOCKED=99 iphone
want "the first start" "Untrusted Developer" X=1 iphone
want "three apps already" "Delete one of them" BUILD_SAYS="maximum number of apps for free development profiles" iphone
want "no iOS part" "Settings > Components > iOS > Get" BUILD_SAYS="iOS 26.4 is not installed" iphone
want "another tool that is missing is not Xcode's iOS part" "the build did not finish" BUILD_SAYS="swiftlint is not installed" iphone
want "no team chosen" "Team > your name (Personal Team)" BUILD_SAYS="Signing for \"kaibo\" requires a development team" iphone
want "the app name is taken" "a new one is made" BUILD_SAYS="cannot be registered to your development team" iphone
want "... and the next try has another" "Done:" X=1 iphone
if [ "$(cat "$HOME/.kaibo-phone/iphone-name")" != "$NAME" ]; then good "... really another"; else bad "same app name again"; fi
for t in 2026-12-22T13:00:00Z 2026-12-22T21:29:00Z 2026-07-01T12:00:00Z 2026-07-01T20:29:00Z; do want "market hours $t" "the US market is open or opens soon" PHONE_NOW=$t iphone; done
for t in 2026-12-22T12:59:00Z 2026-12-22T21:30:00Z 2026-12-26T16:00:00Z 2026-12-25T16:00:00Z 2026-07-01T11:59:00Z 2026-07-01T20:30:00Z; do want "allowed $t" "Done:" PHONE_NOW=$t iphone; done
want "Android: the file" "Done: the app file is in Downloads: kaibo.apk. Put it into your Google Drive" X=1 android
want "Android: release, one phone kind, two workers" "gradlew --no-daemon --max-workers=2 --console=plain -PreactNativeArchitectures=arm64-v8a :app:assembleRelease" X=1 android
not "Android: the key is made once" keytool
if [ "$(find "$HOME/kaibo-android-key" -type f -perm 600 | wc -l | tr -d ' ')" = 2 ]; then good "Android: the key and its password are readable by her alone"; else bad "key rights"; fi
if grep -q kaibo.jks "$A/android/app/build.gradle" && ! grep -q "debug.keystore" "$A/android/app/build.gradle"; then good "Android: her key signs in the project"; else bad "gradle key"; fi
want "studio: the steps" "choose release" X=1 studio
want "studio: open already" "Quit it (Cmd Q)" STUDIO_OPEN=1 studio
want "Android: onto the phone" "adb -s PIX install -r" ADB=PIX android
want "Android: the phone has not said yes to this Mac" "tap Allow" ADB=PIX ADB_STATE=unauthorized android
not "... and nothing is built before it has" gradlew
want "Android: the cable tool does not start: the file all the same" "Done: the app file is in Downloads" ADB_DEAD=1 android
want "Android: the phone does not answer" "Done: kaibo is on the connected Android phone" ADB=PIX ADB_MUTE=1 android
want "Android: the phone says no" "Stopped: the app is built but did not get onto the Android phone" ADB=PIX ADB_NO=1 android
fake "$B/cp" <<< '[ -z "${CP_NO:-}" ] || exit 1; exec /bin/cp "$@"'
want "something nobody thought of still ends with a sentence" "Stopped: something went wrong that this script does not know" CP_NO=1 android
want "... and a stop with its own sentence has only that one" "Stopped: Xcode is 26.2" XC=26.2 iphone
if [ "$(env XC=26.2 "$A/scripts/phone.sh" iphone 2>&1 | grep -c Stopped:)" = 1 ]; then good "... once"; else bad "two sentences"; fi
if [ "$(env PHONE_NOW=2026-12-22T15:00:00Z "$A/scripts/phone.sh" iphone 2>&1 | grep -c Stopped:)" = 1 ]; then good "... also in market hours"; else bad "two sentences in market hours"; fi
rm "$B/cp"
rm -rf "$A/ios" "$A/.build/ios.sum"; want "CocoaPods fails" "Stopped: CocoaPods did not finish" POD_NO=1 iphone
want "... and the next try makes the project again" "Done:" X=1 iphone
sed -i.bak '/WEB_URL/d' "$A/.env"; want "old settings without the web address" "the web address was missing" X=1 iphone
if cmp -s <(sort "$A/.env") <(sort "$A/phone.defaults"); then good "... it is in now, once"; else bad "web address"; fi
printf 'EXPO_PUBLIC_WEB_URL=\n' >> "$A/.env"; sed -i.bak '/WEB_URL=https/d' "$A/.env"; want "... and an empty one" "the web address was missing" X=1 iphone
want "Android: old Java" "Java is 11" JV=11 android
# Node: her own is too new; a fitting one is found, or named
N="$T/kegs/node@24/bin"; REAL=$(command -v node); fake "$B/node" <<< "if [ \"\$1\" = -v ]; then echo v25.9.0; elif [ \"\$1\" = -e ] && [[ \"\$2\" == *'a === 22'* ]]; then exit 1; else exec $REAL \"\$@\"; fi"
want "Node 25 and no other" "brew install node@24" X=1 iphone
mkdir -p "$N"; ln -s "$REAL" "$N/node"; ln -s "$(command -v npm)" "$N/npm"
want "Node 25 beside node@24: goes on" "Done:" X=1 iphone
if grep -q "NODE_BINARY=\"$N/node\"" "$A/ios/.xcode.env.local"; then good "... and Xcode gets it too"; else bad "node for Xcode"; fi
rm "$B/node"
rm "$S/licenses/android-sdk-license"; want "Android: licence" "tick API level 37" X=1 android
sed 's/=sb_publishable_.*/=sb_secret_x/' phone.defaults > "$A/.env"; want "a secret key" "SECRET key" X=1 iphone
# update: always from main, also for a copy that sits on the phone app's old branch while GitHub still has it
G="$T/origin"; git init -q -b main "$G"; mkdir -p "$G/apps/mobile/scripts" "$G/apps/web/src/lib"; cp scripts/phone.sh "$G/apps/mobile/scripts/"; cp phone.defaults "$G/apps/mobile/"
git -C "$G" add -A; git -C "$G" -c user.name=t -c user.email=t@t.t commit -q -m main1; git -C "$G" branch team/mobile/ios-all
git -C "$G" -c user.name=t -c user.email=t@t.t commit -q --allow-empty -m main2
git clone -q -b team/mobile/ios-all "$G" "$T/copy"; A="$T/copy/apps/mobile"; echo keep > "$A/.env"; echo changed >> "$A/phone.defaults"
want "update: main, while the old branch is there" "from main" X=1 update
if [ "$(git -C "$T/copy" rev-parse HEAD)" = "$(git -C "$G" rev-parse main)" ]; then good "... and it is main's newest"; else bad "update: not main's newest"; fi
git -C "$G" branch -q -D team/mobile/ios-all
want "update: main, when the old branch is gone" "from main" X=1 update
if [ "$(cat "$A/.env")" = keep ] && [ -z "$(git -C "$T/copy" status --short --untracked-files=no)" ]; then good "update: her settings stay, the rest is clean"; else bad "update: files"; fi
mkdir -p "$HOME/Projects/kaibot/apps/mobile"; cp -r "$T/home/Projects/kaibo-phone/apps/mobile/scripts" "$HOME/Projects/kaibot/apps/mobile/"; A="$HOME/Projects/kaibot/apps/mobile"
want "the engine's folder" "this is the engine's folder" X=1 iphone
for d in engine/apps/mobile runner/apps/mobile; do
  A="$HOME/Library/Kaibo/$d"; mkdir -p "$A"; cp -r "$T/home/Projects/kaibo-phone/apps/mobile/scripts" "$A/"
  want "the engine's folder after the move: $d" "this is the engine's folder" X=1 iphone
done
want "the engine's folder after the move: update" "this is the engine's folder" X=1 update
echo; if [ "$fails" = 0 ]; then echo PASS; else echo "$fails failed"; exit 1; fi
