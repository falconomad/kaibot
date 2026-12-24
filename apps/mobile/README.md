# kaibo on your iPhone and Android phone (apps/mobile)

The same screens as the web app, as a real app, built on your own Mac for your own phones. Paper money only. No store, no
new account, nothing to pay.

**The iPhone app is on a real phone since 23 December 2026. The Android app has never been on one:** it is checked on a
computer without Android Studio, so your first try is the first real one. If a step does not do what is written here, send
Claude a photo of the screen.

## For you

### Once: get the code (2 minutes)

Open **Terminal** on the Mac and paste this. It makes a folder of its own, so kaibo's own folder is never touched.

```
git clone https://github.com/falconomad/kaibot.git ~/Projects/kaibo-phone
cd ~/Projects/kaibo-phone && git fetch -q origin && git checkout -q -f -B main origin/main && cd apps/mobile && ./scripts/phone.sh update
```

It ends with "This is the newest kaibo for the phones now". The two settings the app needs come with it; you look nothing up.

### iPhone

**When:** not while the US market is open. Kaibo works on this Mac, and a build takes up to 40 minutes, so the script
says no from 90 minutes before the open until half an hour after the close: in Berlin from 14:00 to 22:30. At the weekend
any time.

1. Connect the iPhone to the Mac with the cable and unlock it. If it asks "Trust This Computer?", tap **Trust** and type
   its code.
2. Paste:
   ```
   cd ~/Projects/kaibo-phone/apps/mobile && ./scripts/phone.sh iphone
   ```
3. It checks everything first and says "ok" line by line. If something is missing it stops and says what to click; do that
   and paste the same line again. Nothing breaks when you run it twice.
4. It builds: 15 to 40 minutes. If a window asks for your Mac password
   ("codesign wants to access..."), type it and click **Always Allow**. Leave the iPhone connected and unlocked.
5. It ends with **"Done: kaibo is on ... It opens without the Mac until ..."** with a day.
6. Tap kaibo on the iPhone. The first time it says **Untrusted Developer**: tap **Cancel**, then
   **Settings > General > VPN & Device Management**, tap your Apple ID under "Developer App", then **Trust** (or
   **Allow & Restart**). The iPhone needs internet for this. Then open kaibo.
7. Sign in with your e-mail and the code from the e-mail, then your authenticator code if you use one.

**Rather in Xcode itself?** Paste this instead of step 2; it does the same checks and opens Xcode with kaibo, ready to go:
```
cd ~/Projects/kaibo-phone/apps/mobile && ./scripts/phone.sh xcode
```
Then in Xcode: choose your iPhone at the top, press **Run** (the triangle), and go on with step 6. What you choose there stays
when you run it again. The project cannot be opened without this step first: it is made on your Mac from the app's code.

**After 7 days it stops opening.** That is Apple's rule for a free Apple ID. To renew: cable, and the line of step 2
again. Before the day is best; afterwards works too. You stay signed in.

**What it may ask for, and where that is:**
- **Node 24** (Mac): `brew install node@24`. It finds it by itself; your own Node stays as it is.
- **CocoaPods** (Mac): `brew install cocoapods`.
- **Developer Mode** (iPhone): Settings > Privacy & Security > Developer Mode, near the bottom. Switch it on, tap
  **Restart**. After the restart swipe up, tap **Enable**, type the phone's code. It shows only after step 1.
- **A signing certificate** (Mac): Xcode > Settings > Accounts > your Apple ID > Manage Certificates > **+** > Apple
  Development.
- **Your team** (Mac): in Xcode open `ios/kaibo.xcworkspace` from the folder, click kaibo at the top left, Signing &
  Capabilities, Team: your name (Personal Team).
- **At most 3 apps** from a free Apple ID fit on one iPhone.

### Android

**When:** the same times as for the iPhone. The phone needs Android 7 or later, the Mac 20 GB of free space and Android
Studio (opened once). Android Studio brings its own Java; you set nothing.

**With the cable (the easiest for a first try):**

1. On the phone, switch on the setting that lets the Mac install an app:
   - **Settings > About phone**, and there tap **Build number** 7 times (Samsung: About phone > **Software information** >
     Build number). It says that you are a developer now.
   - Go to **Developer options** (Settings > System > Developer options; Samsung: at the very bottom of Settings) and switch
     on **USB debugging**.
   - **Samsung only**, if USB debugging is grey or the install is refused: Settings > Security and privacy > **Auto Blocker** >
     off. Switch it on again when kaibo is on the phone.
2. Connect the phone to the Mac with the cable and unlock it. It may ask "Allow USB debugging?" now or at step 3: tick
   **Always allow from this computer** and tap **Allow**.
3. On the Mac, open Terminal and paste (you have the code already from the iPhone; if not, do "Once" above first):
   ```
   cd ~/Projects/kaibo-phone/apps/mobile && ./scripts/phone.sh update && ./scripts/phone.sh android
   ```
4. It checks everything first. Look for **"ok   Android phone connected"**. If it says "no Android phone connected", it goes on
   and makes a file instead: stop it with Ctrl C, look at step 1 again, or use a cable that also carries data (some only
   charge). If something is missing it stops and says what to click; then paste the same line again.
5. It builds: 15 to 40 minutes the first time, and it fetches about 3 GB. Leave the phone connected. If the phone asks whether
   to install the app, tap **Install**.
6. It ends with **"Done: kaibo is on the connected Android phone"**. Open kaibo from the phone's list of apps. It does not run
   out, and it needs neither the cable nor the Mac any more. You can switch USB debugging off again.

**Without the cable:** paste the line of step 3 with no phone connected. It ends with "Done: the app file is in Downloads":
`kaibo.apk`. Put it into your Google Drive, open Drive on the phone and tap the file. Android asks once whether Drive may
install apps: **Settings > Allow from this source**, then back, **Install**. If Play Protect says that it does not know the
app: **More details > Install anyway**. (Gmail does not send a file of this kind.)

**Rather in Android Studio:** `./scripts/phone.sh studio`, then Build > Select Build Variant > `release`, your phone at the
top, Run.

**Sign in:** type your e-mail and tap **Email me a code**. Open the e-mail on this phone and tap **Sign in**: your browser asks
to open kaibo, and you are in. Or type the code from the e-mail in kaibo, from any device. Then your authenticator code, if you use one. You stay signed in, and the
iPhone and the web stay signed in too.

**What to look at the first time (10 minutes).** Send Claude a photo of anything that looks wrong:

1. **It opens** without the cable: the logo, then the sign-in page, no grey or empty screen.
2. **Home:** the pot, its change and the chart show the same numbers as the iPhone or the web app.
3. **Top and bottom:** nothing lies under the clock or the camera hole, and the five tabs (Home, Portfolio, Rules, Safety,
   More) are clear of the phone's own buttons or its line.
4. **No yellow line about the dates or the clock** at the top. One that says "market hours or amounts can be wrong here" means
   that this phone counts days differently: send a photo.
5. **Portfolio:** tap a stock; a sheet comes up. The phone's **back** button or swipe closes the sheet, not the app.
6. **Safety:** look only. Pause buying and Sell everything are real commands for your paper run, also from this phone.
7. **Keyboard:** Rules > My lists > New list > type two letters under "Add stocks": the field stays visible above the
   keyboard. Go back without saving.
8. **Leave and come back:** go to another app for a minute and return; the page is still there and reads its figures again.
9. **Without a connection:** flight mode on, then pull Home down: it says that you are offline and keeps the last figures.
   Flight mode off again.
10. **Dark and light:** More > Settings > Theme.

**The key.** The first time, the script makes a key in the folder **kaibo-android-key** in your home folder. Keep that folder
and show it to nobody. Without it a newer kaibo cannot replace the one on the phone.

### A newer version

```
cd ~/Projects/kaibo-phone/apps/mobile && ./scripts/phone.sh update && ./scripts/phone.sh iphone
```

(For Android: `android` at the end.) It gets the newest code, first from the phone app's own branch and later from kaibo's
main one, by itself. Your settings, the key and the app's name stay.

### Notifications

- **iPhone:** they come from the web app on your Home Screen, as today. Apple does not deliver them to an app from a free
  Apple ID. Keep the web app's icon for them.
- **Android:** possible and free, but it needs a free Google "Firebase" project first. Optional. Ask Claude when you want it.

### If something goes wrong

- **"You seem to be offline":** the phone has no connection. Home shows the last figures with their time, for one day.
- **Pause buying or Sell everything without a connection:** it says that the command was not sent. It is not kept and sent
  later; press it again when the connection is back.
- **You lost the phone:** tell Claude at once; that phone's sign-in can be ended from the database.

### The other way: Expo Go

A free app from the store that opens kaibo inside it. It needs a free account at expo.dev, and no Xcode; nothing runs out
after 7 days. `./scripts/phone.sh expo-try` works while the Mac runs it; `./scripts/phone.sh expo-publish` afterwards without
the Mac (nobody we found has written down that this second one works on an iPhone with this version). The stores move Expo
Go to a newer version in early January 2027, and this app then needs an update from us.

Sources, read on 22 December 2026:
[what a free Apple ID allows](https://developer.apple.com/support/compare-memberships),
[Developer Mode](https://developer.apple.com/documentation/xcode/enabling-developer-mode-on-a-device),
[trusting a developer](https://support.apple.com/118254),
[the Xcode it needs](https://docs.expo.dev/versions/v58.0.0/index.md),
[no push with a free Apple ID](https://expo.dev/blog/apple-developer-program-explained-free-vs-paid.md),
[Expo Go's next version](https://expo.dev/changelog/sdk-59-beta.md),
and on 23 December 2026: [where Android's developer options are](https://developer.android.com/studio/debug/dev-options),
[Samsung's Auto Blocker](https://www.samsung.com/uk/support/mobile-devices/protect-your-galaxy-device-with-the-new-auto-blocker-feature/),
[apps from outside the Play Store](https://developer.android.com/developer-verification/guides).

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
- CI: the `mobile` job in `.github/workflows/ci.yml` runs on changes to `apps/mobile/` or `packages/shared/` or
  `apps/web/src/` (the app runs its hooks and words), and on main. It is not a required check.
- Pictures beside the web, accessibility and the bundle check: `tools/shots/README.md`. Icon: `tools/icons.py`.
- `scripts/phone.sh`: the owner's way to her phones; `tools/phone_test.sh` rehearses every message with stand-ins (run it
  after each change; the Mac's bash is 3.2). `ios/` and `android/` are generated and stay out of git. `app.config.js` takes
  the iPhone app's name from her Mac. `expo-notifications` has `enableRemoteNotifications: false`: a free Apple team cannot
  sign the push entitlement, and with it the build fails. `phone.defaults` holds public values only.
- Android notifications: add `"googleServicesFile": "./google-services.json"` under `android` in app.json once the owner has
  a Firebase project (the file stays out of git; give it to the build as a copy beside app.json), then build again.
- Upgrading the SDK: only when the App Store's Expo Go has moved: `npx expo install expo@^<sdk> --fix`, then the
  checks above.
