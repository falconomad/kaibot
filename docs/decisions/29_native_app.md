# Decision 29: a native app for iPhone and Android, built with Expo, for the owner's own devices

- **Status:** **Accepted** by the owner, 12 Dec 2026, 20:34 Berlin (in chat with Product), and amended by her at 20:36:
  "the app will never be published to the App Store or Play Store; it is for testing on her own devices only".
  Recorded by Frontend (lane mobile-lead).
- **When (the owner, 14 Dec 2026, 21:13 Berlin, in chat with Product):** Claude **starts the native app before
  10 Jan 2027** and leaves her **a clear guide**. This replaces the parking of 12 Dec 2026 ("starts in January after
  the Google Cloud move", milestone M33). The guide is `apps/mobile/README.md` (section 6): in plain words, how she
  installs and opens the app on her own devices, signs in, what works and what does not yet, and what to do when it
  stops opening; it is updated with every M33 pull request that changes any of that. Nothing else in this record
  changes: own devices only, never the stores, paper only, no paid account.
- **Number:** 29, the next free number on main on 12 Dec 2026 (28 is the web-push record, `28_web_push_transport.md`).
- **What it changes:** a second client, `apps/mobile/`, beside the web app. Nothing in the engine, the database, the
  limits or the order path. **Paper only**, as everywhere: the app reads the same owner-checked `kb_*` answers as the
  web and sends nothing the web cannot send. No broker key, no live URL, no order path.
- **What it does not change:** `apps/web` stays as it is and keeps deploying to Vercel. It stays the full product;
  the app follows it.
- **Decision 26, row 11** ("Native store apps ... until a company exists") still stands for the **stores**: this
  record lifts it for **building and running on the owner's own devices** only. No store account, no store listing,
  no review, no paid Expo or Apple plan (section 7).

## 1. The choice: React Native with Expo (managed workflow), TypeScript, Expo Router

| | Expo (managed) + Expo Router | Bare React Native | Flutter / native Swift + Kotlin |
|---|---|---|---|
| Language | TypeScript, as the web | TypeScript | Dart / two languages |
| Shares the web's pure modules | yes, as they are (section 3) | yes | no |
| On the owner's iPhone with no Mac build | yes, Expo Go (section 6) | no | no |
| Native folders to maintain | none (generated on demand by `expo prebuild`) | `ios/`, `android/` | both |
| Routing | files, like the web's page map | a library to wire | its own |

Expo is React Native's recommended framework; its managed workflow keeps no `ios/` or `android/` folder in the repo,
so the app stays TypeScript only and anyone can build it again from `package.json`. Expo Router gives one file per
screen with the same names as the web's routes.

**The SDK.** The app is on **Expo SDK 58** (React Native 0.88, React 19.3) since 22 Dec 2026: Expo Go from the App
Store and from Google Play is the version a phone can install for free, it supports one SDK at a time, and Expo's
changelog says both stores' builds are on SDK 58 ("will update to SDK 59 in early January, and stay on SDK 58 until
then", SDK 59 beta, 16 Dec 2026). It was on SDK 54 before, while Apple had not approved newer builds. **When the stores
move to SDK 59 (early January 2027), Expo Go stops opening this app until it moves too**: one pull request, `npx expo
install expo@^59 --fix` and the checks (#1414). SDK 58 needs Node.js 22.13 or later on the Mac.

## 2. Screens: the web's, nativized

Same destinations, same words, same look; native components (no web view):

- The seven destinations of page map v5 (`docs/design/page_map_v5.md`): Home, Positions, Activity, Results, Rule,
  Safety, Settings; Help ("How kaibo decides") under More.
- Phone tabs as on the web: **Home · Positions · Activity · Safety · More**; Results, Rule, Settings and Help under
  More.
- The words are the web's (`docs/design/content_guide.md`); where a sentence is built in `apps/web/src/lib`, the app
  imports it (section 3) rather than copying it.
- Every state the web has: loading, empty, error, offline, and the halted and not-running rows.
- **The update rule:** every web feature gets its native twin in the same pull request, or a `native-app` issue in
  milestone M33 that names the web pull request. Product checks this at review: a web PR that adds or changes a screen
  says "native: same PR" or "native: #<issue>".

## 3. What is shared with the web, and what is not

**Shared, now, without moving a file** (six web lanes are editing `apps/web` tonight):

- `packages/shared/` re-exports the web's pure modules from `apps/web/src/lib` (formatting, the rule text, the
  results maths, the pot and SPY arithmetic, the next-action line, the engine clock, the e-mail and second-factor code
  checks, the brand name) and the `kb_*` answer types (types only). The app imports `@kaibot/shared/<module>`.
- New shared modules written for the app, which the web adopts later: `kbapi.ts` (the `kb_*` calls on any client,
  with the web's numeric fix-ups), `queryKeys.ts` (the web's cache keys), `chart.ts` (the pot chart's maths: views,
  ranges, ticks, below peak), `engine.ts` (the engine state of the header chip, ported from `Shell.tsx`).
- **Design tokens:** one source, the web's `apps/web/src/tokens.css` and `v4tokens.css`. A generator
  (`packages/shared/scripts/gen_tokens.ts`) writes `packages/shared/src/tokens.ts` (colours for dark and light, the
  type scale, spacing, corners, sizes, motion); the app's test and its CI job fail when the two drift.
- Metro (the app's bundler) and Jest read those folders; every package resolves from `apps/mobile/node_modules`.

**Not shared:** components and pages (DOM and CSS against React Native views), the web's `api.ts` as a value (it
builds its client from Vite's env), the service worker, the Vercel functions (`apps/web/api/`; the app has no
same-origin server, so live prices between closes need their own issue), the CSS.

**Later:** the pure modules move from `apps/web/src/lib` into `packages/shared/src` and the web imports them from
there, once the web lanes settle (issue in M33, with the list of which modules are pure and which touch the DOM).

## 4. Sign-in

- **E-mail one-time code** (Supabase Auth's e-mail OTP): the app asks for the e-mail, Supabase sends the code, the
  owner types it. The code needs no link domain, and the web's installed app already signs in this way.
- **The e-mail's button opens the app on a phone** (owner, 23 Dec 2026). It leads to the website's `/open`
  (`apps/web/src/lib/openlink.ts`): a phone is handed on to `kaibo://open`, a computer to the website. A link that opens
  the app without a page in between (universal links) stays out: Apple gives it only to a paid developer account.
  `docs/ops/sign_in_email.md` has the flow and the e-mail's text.
- **Invite-only stays the server's:** the code is sent only to an account that exists (`shouldCreateUser: false`);
  `kb_me` and the `kb_*` owner checks decide what an account reads. Registering from an invite stays on the web until
  its issue.
- **Second factor:** an account with a verified authenticator factor is asked for its code before anything of the
  dashboard is fetched (`lib/mfa.ts`, as the web).
- **The session** is kept in the device's keychain (iOS) or keystore-backed storage (Android) through
  `expo-secure-store`, never in AsyncStorage. Sign-out removes it.

## 5. Push notifications

- **The sender is not this record's:** the notify lane builds the outbox, Web Push to the installed web app, and Expo
  push for the app.
- **iPhone: through the installed web app.** Remote push to a native iPhone app needs an Apple Push Notification
  service key, which only a paid Apple Developer Program membership gives, and Expo Go cannot receive remote push.
  Without a paid account the iPhone gets its notifications from the web app added to the home screen (Web Push, iOS
  16.4 and later; decision 28, `28_web_push_transport.md`). The native app can show local notifications only.
- **Android:** remote push needs a development build (Expo Go on Android has had no remote push since SDK 53) and a
  free Firebase project's FCM credentials. That is free; it works on her Android device if she has one.
- **E-mail alarms stay the fallback** for everything that matters: no safety rule depends on a notification arriving.

## 6. How the owner runs it (free)

1. **iPhone, first: Expo Go.** A free Expo account; Expo Go from the App Store; on the Mac `npx expo start` in
   `apps/mobile`; scan the QR code with the iPhone's camera. Since 12 May 2026 Expo Go loads only projects of the
   signed-in Expo account, so the Mac and the phone sign in to the same free account.
2. **iPhone, when Expo Go is not enough** (a native module Expo Go lacks): a development build from the Mac with
   Xcode and a **free Apple ID** ("Personal Team"). Apple's free provisioning: the app runs on her own devices only,
   **stops opening 7 days after it was installed** until it is built and installed again from the Mac, and at most 3
   such apps per device. Remote push, Sign in with Apple and iCloud are not available on a free account.
3. **Android:** Expo Go from the Play Store first; for what Expo Go cannot do, a locally built APK
   (`npx expo run:android --variant release`, or Gradle after `npx expo prebuild`) installed directly. No Play Store.

The steps in plain words are in `apps/mobile/README.md`.

## 7. Left to the owner

- **Stores: never** (her word, 12 Dec 2026). Store accounts, listings, review texts, privacy labels and store review
  are out of scope; decision 26 row 11 stands for the stores.
- **A paid Apple Developer account** (99 USD a year) only if she later wants remote push in the native iPhone app or no
  weekly re-install. Not bought, not asked for.
- **No paid Expo or EAS plan.** EAS Build's free tier is not needed: every build here is local.

## References

Expo changelogs "Expo Go and the App Store in May 2026" (4 May 2026), "Changes to project loading behavior in Expo
Go" (13 May 2026), SDK 57 (30 Jun 2026), SDK 58 (15 Oct 2026); Expo docs, Notifications (SDK 58 reference:
"unavailable in Expo Go on Android from SDK 53", "a development build is required"); Expo blog "Apple Developer
Program explained: free vs paid" (free provisioning: own devices, 7-day expiry, 3 apps; remote push needs the paid
membership). All read on 12 Dec 2026. Page map v5, content guide, charts v1, type and shape scale (`docs/design/`).
Decisions 26, 27 (multi-user), 28 (web push).
