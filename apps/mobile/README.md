# kaibo for iPhone and Android (apps/mobile)

The web app's screens, as a native app, for the owner's own phones only (decision 29,
`docs/decisions/29_native_app.md`). Paper only. Never published to a store. Expo SDK 58, React Native, TypeScript,
Expo Router.

What is in it today: sign-in (e-mail code, then the authenticator code if the account has one) and **Home** (the pot,
its change, the same amount in SPY, the next action, the pot chart in $ / % / Below peak, the experiment row). The
other destinations say "comes later" and name the web page meanwhile; their issues are in milestone M33, label
`native-app`.

## Run it on your iPhone (Expo Go, free)

You need: the Mac with the kaibot folder, the iPhone, both on the same Wi-Fi.

1. **On the Mac, once:** install Node.js 22 (nodejs.org, the LTS installer) if `node -v` in Terminal does not
   print v22.13 or later.
2. **On the Mac, once:** in Terminal:
   ```
   cd ~/Projects/kaibot/apps/mobile     # the kaibot folder; yours may be elsewhere
   npm ci
   ```
3. **On the Mac, once:** make a file called `.env` in `apps/mobile` (copy `.env.example`) and fill in the two values
   the web app uses in Vercel: the Supabase project URL and its **publishable** key. Never a secret key. The file is
   not committed.
4. **Once:** make a free Expo account at expo.dev (no plan, no card). In Terminal: `npx expo login`. Since May 2026
   Expo Go opens only projects of the account it is signed in with, so the phone and the Mac use the same account.
5. **On the iPhone, once:** install **Expo Go** from the App Store and sign in with that Expo account.
6. **Each time:** on the Mac, in `apps/mobile`: `npx expo start`. A QR code appears in Terminal. Open the iPhone's
   Camera, point it at the code, tap the banner: the app opens in Expo Go.
   If the iPhone cannot reach the Mac (a guest or office Wi-Fi), use `npx expo start --tunnel` instead.
7. Sign in with your e-mail, type the code from the e-mail, then your authenticator code if you use one.

The app runs while `npx expo start` runs on the Mac and changes appear as soon as a file is saved. Close it with
Ctrl+C in Terminal.

If Expo Go says the project needs a different SDK: Expo Go on the App Store supports one SDK at a time, and this app
is pinned to the one the App Store's Expo Go runs (SDK 58 on 22 Dec 2026; SDK 59 from early January 2027). Tell Product; the fix is one pull request.

## On the iPhone without the Mac running (a development build, free Apple ID)

Only when Expo Go is not enough. You need Xcode (free, Mac App Store) and your Apple ID.

1. In Xcode: Settings › Accounts › + › Apple ID. This makes a free "Personal Team".
2. Connect the iPhone with a cable; on the iPhone allow "Trust this computer". Turn on Developer Mode on the iPhone
   (Settings › Privacy & Security › Developer Mode) when it asks.
3. In Terminal, in `apps/mobile`: `npx expo run:ios --device --configuration Release` and pick the iPhone. The first
   time, Xcode may ask you to choose your Personal Team under Signing & Capabilities of the `ios` project it made,
   and Terminal may offer to install CocoaPods: say yes.
4. On the iPhone: Settings › General › VPN & Device Management › your Apple ID › Trust.

**The 7-day limit:** with a free Apple ID, Apple lets the app open for **7 days** after it was installed. After that
it does not start until you run step 3 again (2 minutes with the phone on the cable). At most 3 such apps per phone.
Remote push notifications do not work in it (Apple gives them to paid accounts only): notifications on the iPhone
come through the web app added to the home screen. A paid Apple Developer account (99 USD a year) removes both
limits; it is not needed and not bought.

## Android

1. **Expo Go:** install Expo Go from the Play Store, sign in with the same Expo account, scan the QR code of
   `npx expo start` from inside Expo Go.
2. **Without the Mac running:** a locally built APK. Install Android Studio (free) once, then in `apps/mobile`:
   `npx expo run:android --variant release` with the phone on a cable and USB debugging on, or copy the APK from
   `android/app/build/outputs/apk/release/` to the phone and open it (allow "install unknown apps" for the Files app).
   No Play Store, no account.

## For engineers

```
npm ci
npm run lint        # ESLint (eslint-config-expo)
npm run typecheck   # tsc, strict
npm test            # Jest + React Native Testing Library, once as iOS and once as Android
npm run tokens      # rewrite packages/shared/src/tokens.ts from the web's token CSS
```

- Shared code: `@kaibot/shared/<module>` is `packages/shared/src/<module>.ts`; most of those re-export the web's
  pure modules in `apps/web/src/lib` (decision 29, section 3). Never import `apps/web/src/lib/api.ts` as a value.
- Tokens: `@kaibot/shared/tokens`, through `useTheme()` (`src/theme.tsx`); never a colour literal in a screen.
- Data: `useKb()` gives the `kb_*` answers (`packages/shared/src/kbapi.ts`); cache keys from
  `@kaibot/shared/queryKeys`. Only owner-checked `kb_*` functions; a missing one is a hand-off to Backend.
- CI: the `mobile` job in `.github/workflows/ci.yml` runs on changes to `apps/mobile/` or `packages/shared/` and on
  main; it is not a required check and never runs for a web-only change.
- Upgrading the SDK: only when the App Store's Expo Go has moved: `npx expo install expo@^<sdk> --fix`, then the
  checks above.
