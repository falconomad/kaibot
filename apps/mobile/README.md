# kaibo on your iPhone and Android phone (apps/mobile)

The same screens as the web app, as a real app, for your own phones only. Paper money only. It is not in any store, it
costs nothing, and it needs no paid Apple or Google account.

**Not tried on a real phone yet.** Everything below is built and checked on a computer. The first real try is yours; if
a step does not do what is written here, send Claude a photo of the screen.

## For you

### Which way?

| | You need | Works without the Mac? |
|---|---|---|
| **1. Try it** (start here) | the Mac, the phone, the same Wi-Fi | no: only while the Mac runs it |
| **2. Keep it** | step 1 done once | yes |
| **3. Android app file** | an Android phone | yes, and it is a normal app with its own icon |

Ways 1 and 2 open kaibo inside **Expo Go**, a free app from the store. On an iPhone that is the only free way that
lasts. (Apple lets a free account install an app of its own for 7 days at a time only.)

### Once, before anything else (about 10 minutes)

1. Go to **expo.dev** and make a free account. No plan, no card.
2. On each phone: install **Expo Go** (App Store or Play Store), open it and sign in with that account. It must be the
   same account everywhere: Expo Go opens only your own projects.
3. On the Mac: if you have no Node.js, get the "LTS" version from **nodejs.org** and install it.
4. On the Mac, open **Terminal** and paste this. It makes a separate copy of the code for the phones, so the engine's own
   folder is never touched:
   ```
   git clone "$(git -C ~/Projects/kaibot remote get-url origin)" ~/Projects/kaibo-phone
   ```

### 1. Try it (about 5 minutes)

1. In Terminal:
   ```
   cd ~/Projects/kaibo-phone/apps/mobile && ./scripts/phone.sh try
   ```
2. The first time it asks for two values. They are in Vercel: your kaibo project, Settings, Environment Variables. Copy
   `VITE_SUPABASE_URL` and `VITE_SUPABASE_PUBLISHABLE_KEY`. (These two are public. If you paste a secret key by
   mistake, it says so and stops.) The third is the address of your kaibo web app, for logos and live prices.
3. A square code appears. **iPhone:** open the Camera, point it at the code, tap the yellow line. **Android:** open Expo
   Go and tap "Scan QR code". If the phone asks to find devices on your network, allow it.
4. Sign in with your e-mail and the code from the e-mail, then your authenticator code if you use one.

Press Ctrl+C in Terminal to stop. If the phone cannot find the Mac: both must be on the same Wi-Fi, not a guest one.

### 2. Keep it: opens without the Mac

1. In Terminal:
   ```
   cd ~/Projects/kaibo-phone/apps/mobile && ./scripts/phone.sh publish
   ```
2. The first time, say yes when it asks to make the project "kaibo" in your Expo account.
3. At the end it prints an address. Open it on the Mac: it shows a square code. Scan it as in step 1.
4. kaibo now opens from Expo Go, on its start page under your recent projects, with the Mac off.

**Honest note for the iPhone:** Expo says that Expo Go opens your own published projects, and makes this kind of square
code for it, but we found nobody who wrote down that it worked on an iPhone with this version. If it does not open, way 1
still works; tell Claude.

A newer version later: run the two lines under "When there is a new version", then `publish` again.

### 3. Android: a normal app

1. In Terminal:
   ```
   cd ~/Projects/kaibo-phone/apps/mobile && ./scripts/phone.sh apk
   ```
2. When it asks to make a "keystore", say yes. Expo builds the app on its own computers: 10 to 45 minutes, sometimes with a
   wait before that. The free plan allows 15 of these a month; you need one now and then. No Android Studio.
3. It ends with an address. Open it **on the Android phone**, download the file and open it. Android asks once whether your
   browser may install apps: allow it.

After that, `publish` updates this app too: close it, open it, and once more. Keep your Expo account: the key that lets a
newer file replace this one is kept there.

### When there is a new version

```
cd ~/Projects/kaibo-phone && git checkout -- apps/mobile/app.json && git pull && cd apps/mobile && ./scripts/phone.sh publish
```

### Notifications

- **iPhone:** they come from the web app on your Home Screen, as today. Apple does not deliver them to an app like this
  one without a paid account (99 US dollars a year). Keep the web app's icon for them.
- **Android, in Expo Go:** none. The web app gives them.
- **Android, the app file:** possible and free, but it needs a free Google "Firebase" project first. Optional. Ask Claude
  when you want it.

### If something goes wrong

- **"Incompatible SDK version" or "requires a newer version":** Expo Go in the stores runs one version at a time. Today
  that is 58, and so is this app. Expo says the stores move to 59 in early January 2027: then this app needs an update
  from us. Tell Claude. The Android app file (3) keeps working.
- **"You seem to be offline":** the phone has no connection. Home shows the last figures with their time, for one day.
- **Pause buying or Sell everything pressed without a connection:** it says "The command was not sent". It is not kept
  and sent later; press it again when the connection is back.
- **You lost the phone:** in the Supabase dashboard open Authentication, Users, your account, and sign it out everywhere;
  or ask Claude for the steps.

What leaves your Mac: for 2 and 3, the app's code goes to your own Expo account (not the engine, no secret, no figures).
Sources, read on 22 December 2026: [what the free plan has](https://expo.dev/pricing.md),
[Expo Go opens only your own projects](https://expo.dev/changelog/expo-go-loading-changes-may-2026.md),
[the square code for a published app](https://docs.expo.dev/more/qr-codes.md),
[an app file for Android](https://docs.expo.dev/build-reference/apk.md),
[the move to 59](https://expo.dev/changelog/sdk-59-beta.md),
[notifications](https://docs.expo.dev/versions/v58.0.0/sdk/notifications.md).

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
- Pictures beside the web, accessibility and the bundle check: `tools/shots/README.md`. Icon: `tools/icons.py`.
- `eas.json`, `scripts/phone.sh`, `/.easignore`: the owner's way to her phones. The cloud build gets the app, the shared
  modules and nothing else (tried with eas-cli 28.5.0's own copy step; it bundles from that copy alone). One runtime,
  `exposdk:58.0.0` (policy `sdkVersion`), so one published update serves Expo Go and the APK. After adding a package with
  native code, build a new APK before publishing: an old one would get code it cannot run.
- Android notifications: add `"googleServicesFile": "./google-services.json"` under `android` in app.json once the owner has
  a Firebase project (the file stays out of git; give it to the build as an EAS file variable), then build a new APK.
- Upgrading the SDK: only when the App Store's Expo Go has moved: `npx expo install expo@^<sdk> --fix`, then the
  checks above.
