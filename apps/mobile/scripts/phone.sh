#!/usr/bin/env bash
# Puts the kaibo app on the owner's own phones with a free Expo account (README.md, "For you"). Nothing here touches the
# engine, the database or the stores, and no secret is asked for or sent: the two values in .env are the public ones the
# web app also uses.
#   ./scripts/phone.sh try       the phone and this Mac on the same Wi-Fi; stops when you press Ctrl+C
#   ./scripts/phone.sh publish   opens without the Mac afterwards; run it again to send a newer version
#   ./scripts/phone.sh apk       an app file for Android, made in Expo's cloud
set -euo pipefail
cd "$(dirname "$0")/.."
EAS=(npx --yes eas-cli@28.5.0)
say() { printf '\n%s\n' "$*"; }
stop() { printf '\nStopped: %s\n' "$*" >&2; exit 1; }
json() { node -p "const c = require('./app.json').expo; $1"; }

ready() {
  command -v node >/dev/null || stop "Node is not installed. Get the LTS version from https://nodejs.org, then run this again."
  node -e 'const [a, b] = process.versions.node.split(".").map(Number); process.exit(a > 22 || (a === 22 && b >= 13) ? 0 : 1)' || stop "Node is too old ($(node -v)). Get the LTS version from https://nodejs.org, then run this again."
  [ -f .env ] || settings
  local url key
  url=$(sed -n 's/^EXPO_PUBLIC_SUPABASE_URL=//p' .env); key=$(sed -n 's/^EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY=//p' .env)
  case "$url" in https://*) ;; *) stop "the address in apps/mobile/.env does not start with https://. Delete that file and run this again." ;; esac
  public "$key"
  [ -d node_modules ] && [ node_modules -nt package-lock.json ] || { say "Getting the app's parts (a few minutes the first time) ..."; npm ci --no-audit --no-fund; touch node_modules; }
}
# Only a publishable key may go into an app: a secret one opens the whole database to whoever holds the phone.
public() {
  case "$1" in
    "") stop "the key is missing. Delete apps/mobile/.env and run this again." ;;
    sb_publishable_*) ;;
    sb_secret_*) stop "that is a SECRET key. Use the publishable one (sb_publishable_...)." ;;
    *) KEY="$1" node -e 'const p = process.env.KEY.split("."); let r; try { r = JSON.parse(Buffer.from(p[1], "base64url")).role } catch {} process.exit(r === "anon" ? 0 : 1)' || stop "that is not the publishable key. It starts with sb_publishable_." ;;
  esac
}
settings() {
  local url key web
  say "Two values, once. In Vercel: your kaibo project > Settings > Environment Variables."
  read -r -p "VITE_SUPABASE_URL: " url
  read -r -p "VITE_SUPABASE_PUBLISHABLE_KEY: " key
  read -r -p "The address of your kaibo web app (https://..., for logos and live prices; Enter to skip): " web
  case "$url" in https://*) ;; *) stop "the first value should start with https://" ;; esac
  public "$key"
  printf 'EXPO_PUBLIC_SUPABASE_URL=%s\nEXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY=%s\nEXPO_PUBLIC_WEB_URL=%s\n' "$url" "$key" "$web" > .env
}
link() {
  ID="$1" node -e 'const fs = require("fs"), d = JSON.parse(fs.readFileSync("app.json")), e = d.expo, id = process.env.ID;
    e.extra = { ...e.extra, eas: { ...e.extra?.eas, projectId: id } }; e.updates = { ...e.updates, url: `https://u.expo.dev/${id}` };
    fs.writeFileSync("app.json", JSON.stringify(d, null, 2) + "\n")'
}
# Expo's side: signed in, a project of its own, and the same values there (a published app does not see this Mac's .env).
linked() {
  "${EAS[@]}" whoami >/dev/null 2>&1 || { say "Sign in to your free Expo account:"; "${EAS[@]}" login; }
  # the project's name at Expo is kept beside app.json (.expo-link, not in git), so a newer version of the code finds it again
  [ -f .expo-link ] && link "$(cat .expo-link)"
  [ "$(json 'c.extra?.eas?.projectId ?? ""')" ] || { say "Making the project 'kaibo' in your Expo account:"; "${EAS[@]}" init; }
  local id; id=$(json 'c.extra?.eas?.projectId ?? ""')
  [ "$id" ] || stop "Expo gave no project. Send the lines above to Claude."
  link "$id"; echo "$id" > .expo-link
  grep '^EXPO_PUBLIC_[A-Z_]*=.' .env > .expo-settings
  trap 'rm -f .expo-settings' EXIT
  "${EAS[@]}" env:push preview --path .expo-settings --force
}
case "${1:-}" in
  try)
    ready
    # an iPhone's Expo Go opens only what the same account runs
    npx expo whoami >/dev/null 2>&1 || { say "Sign in to your free Expo account (the same one as in Expo Go):"; npx expo login; }
    say "Open the camera (iPhone) or Expo Go (Android) and scan the square code below. Leave this window open."
    npx expo start ;;
  publish)
    ready; linked
    "${EAS[@]}" update --channel phone --environment preview --message "${2:-kaibo}" --non-interactive
    sdk=$(node -p 'require("expo/package.json").version.split(".")[0]')
    say "Published. Open this page on the Mac and scan its square code with the phone:"
    echo "https://qr.expo.dev/eas-update?slug=exp&projectId=$(json 'c.extra.eas.projectId')&runtimeVersion=exposdk:${sdk}.0.0&channel=phone" ;;
  apk)
    ready; linked
    say "Expo makes the app in its cloud: 10 to 45 minutes, sometimes a queue before that. Say yes to a new keystore."
    # only what .easignore lets through is sent, without the repository's history
    EAS_NO_VCS=1 EAS_PROJECT_ROOT="$(cd ../.. && pwd)" "${EAS[@]}" build --platform android --profile phone
    say "Open the link above on the Android phone, download, and allow the install when it asks." ;;
  *) sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
