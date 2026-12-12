# Push notifications on the owner's phone

Owner's request, 12 Dec 2026: a push notification for every buy and sale, and the plan before the orders go out.
Built by lane notify (#1233 M-7, #1376) on decision 28 (`docs/decisions/28_web_push_transport.md`: standard Web Push
with VAPID, one Supabase Edge Function as sender) and lane web2's first card (#1379). Free only, no app store, no paid account. Changes no trading behaviour.

What changed against decision 28: the owner asked for every order with its ticker and price, so tickers and amounts
are shown on the lock screen (decision 28 proposed none); the VAPID key pair is made by the sender itself, so the owner has no key step and nothing is set in Vercel (decision 28 section 5 had the owner make it); every kind is on by default; there is a test button.

## What she gets

| Kind (Settings switch) | When | Example | Tap opens |
|---|---|---|---|
| Plan | as soon as the decision is journalled (`multi_day_decision`), usually the night before | **Plan for Wed 16 Dec, 21:50 (15:50 ET)** · Sell 2 (PFE, BIIB), buy 3 (COST, …). | Activity |
| Reminder | 10 minutes before the send window (the session's close less 10 minutes; early closes from the calendar) | **Orders go out in 10 minutes: 2 sells, 3 buys** · At 21:50 (15:50 ET). Sell PFE, BIIB; buy COST, … | Activity |
| Each order | when the order's outcome is final: all shares filled, or the engine says it expired, or the close + 20 min | **Bought 6 COST at $912.40** · **Sold 140 PFE at $28.38 · ▼ −$17.35** · **Bought 26 of 48 APA at $45.54** (22 not filled: …) · **Sale of 140 PFE not filled** (the broker refused it: …) · **Buy of COST not sent** (held back before sending: …) | Activity |
| Summary | when every order of the send is final (or the close + 25 min) | **Orders done: 2 sold, 3 bought, all filled** | Activity |
| Safety (on by default, also in quiet hours) | a halt; a critical engine event (books differ, sale refused all window, due sale not sent, watchdog sold, account restricted, ...); a last-resort stop's sale; kaibo not running in market hours | **Halted: kaibo stopped new buys** · **Last-resort stop sold 4 TSLA at $361.00 · ▼ −$204.62** · **kaibo is not running** | Safety |

- Times: her time first, US market time in brackets (content guide section 4), from `kaibot.notify_config.tz`
  (Europe/Berlin).
- A sale's gain or loss is against the book's average cost at the last close before the sale
  (`kaibot.ledger_position`, as the Closed list computes it), before fees.
- Partial fills are folded into the order's one notification. A fill that arrives after the final word (the engine
  was down at the close) sends one "Update: ..." that replaces it on the phone (same tag).
- A large send means many notifications: up to one per order, so up to 54 on a Wednesday. Settings says so; turning
  "Each order" off keeps the summary.
- Quiet hours (optional, per device, her time): everything but safety waits until they end; a reminder that would
  arrive after its send is dropped.

## How it works (never touches the engine)

```
engine --insert--> kaibot.event --AFTER INSERT trigger (one small row, errors swallowed)--> kaibot.notify_outbox
pg_cron every minute: kaibot.notify_tick() --> notify_order / notify_send state --> notify_message + notify_delivery
                      --> pg_net poke (only when something is due) --> Edge Function notify-send
notify-send: kb_notify_claim --> Web Push (VAPID, aes128gcm) to apple/google/mozilla push service, or Expo push
             --> kb_notify_report (sent / retried up to 5 times / device gone)
```

- The trigger runs only for the event types it needs (its WHEN clause), has a 250 ms lock timeout and an exception
  block: a broken, missing or locked outbox never fails or holds the engine's insert (tests/test_push_notifications_sql.py).
- Dry run: `update kaibot.notify_config set dry_run = true;` writes every would-be notification (rows with status
  `dry_run`) and sends nothing. The test button still sends. Back: `... set dry_run = false;`.
- Keys: the VAPID key pair is made by `notify-send` itself on its first run (WebCrypto) and the private half is
  stored in Vault as `kaibot_notify_vapid_private`; it is never printed, logged, committed or sent anywhere but Vault.
  The public half is in `kaibot.notify_config.vapid_public`; the app reads it through `kb_notify_status`, so nothing is
  set in Vercel. Expo needs no key.
- `notify-send` is deployed with JWT verification off: it takes no input and only drains what the database has
  already queued, with its own service key, so a stray call sends nothing that was not due.
- What the engine does not journal (engine issues for after the 16 Dec release): the order's fees per fill (the gain
  is before fees); the realised gain of a sale (computed from the ledger's average cost here); a withheld or skipped
  item's side (taken from the plan: a sale is never withheld).

## Deploy (Product, outside 09:30-16:00 ET, before Tue 15 Dec's decision)

1. Apply `migrations/0073_push_notifications.sql` (docs/ops/migrations_pending.md, step 60) and run its checks.
2. Deploy the Edge Function `supabase/functions/notify-send` (index.ts and webpush.ts), JWT verification off.
3. Call it once (`curl -X POST https://<project>.supabase.co/functions/v1/notify-send`): it makes the key pair.
   Check: `select vapid_public is not null from kaibot.notify_config;` true.
4. The dashboard deploys on merge; Settings > This device > Notifications then offers "Turn on for this device".

## What she does on her iPhone (the free path on iPhone)

Needs iOS 16.4 or later (Settings > General > About > iOS Version). Push works only in the app added to the Home
Screen, not in a Safari tab.

1. On the iPhone, open **Safari** (not Chrome) and go to the kaibo dashboard address.
2. Tap the **Share** button (the square with an arrow, at the bottom), scroll, tap **Add to Home Screen**, then **Add**.
3. Close Safari. Open **kaibo from its icon** on the Home Screen.
4. Sign in inside the app (the 6-digit code from the sign-in e-mail; the Home Screen app has its own sign-in).
5. Go to **Settings > This device > Notifications**. Leave the switches as they are (all on) or untick what you do
   not want; optionally set quiet hours.
6. Tap **Turn on for this device**. iOS asks "kaibo Would Like to Send You Notifications": tap **Allow**.
7. Tap **Send test notification**. "Test from kaibo" should appear within a minute, also with the app closed.
   Tapping it opens Settings in the app.
8. Optional, recommended: in the iPhone's **Settings > Notifications > kaibo**, make sure Lock Screen, Banners and
   Sounds are on; if a Focus is used in the evening, add kaibo to its allowed apps (the send is at 21:50 her time).

If nothing arrives: check the device list on the same card ("last delivered ..." or "last error ..."), that the app was
opened from the icon (not Safari), and that iOS's Settings > Notifications > kaibo allows notifications. If the app is
removed from the Home Screen, iOS ends the subscription: add it again and turn notifications on again.

## On an Android phone

Web push (works today, free): open the dashboard in **Chrome**, menu (three dots) > **Install app** (or **Add to
Home screen**), open kaibo from the icon, sign in, Settings > This device > Notifications > **Turn on for this
device** > **Allow**, then **Send test notification**. It also works in a Chrome tab without installing, but the
installed app is steadier. Android's battery saver can delay pushes: Settings > Apps > Chrome > Battery > Unrestricted.

Native app (apps/mobile, lane mobile-lead; second, not needed for the plan notices): the database and the sender
already take Expo push tokens (`kb_notify_subscribe('expo', 'ExponentPushToken[...]', ...)`) and send through Expo's
free push service. What works where, plainly:

- **Expo Go: no.** Since Expo SDK 53, Expo Go no longer receives push notifications (the app is on SDK 58), on
  Android or iPhone.
- **Android, a development build or a local APK: yes, free.** It needs the app built once (`npx expo run:android` on
  the Mac, or a free EAS build), a free Expo account for the project id behind the push token, and the Firebase
  (FCM) credentials of a free Firebase project uploaded to Expo. No store, no payment.
- **iPhone, native app: no, without a paid Apple Developer account** (99 USD a year): Apple issues push credentials and
  installs outside the App Store/TestFlight only to paid accounts (a free account's sideloaded build expires after
  seven days and cannot receive push). **On iPhone the free path is the Home Screen web app above.**

## What does not work, by phone

| | iPhone (iOS 16.4+) | Android |
|---|---|---|
| Web app from the Home Screen | works (the path to use) | works |
| Web page in a browser tab | no (iOS allows push only for Home Screen apps) | works in Chrome |
| iOS below 16.4 | no web push at all | n/a |
| Native app in Expo Go | no | no (SDK 53+) |
| Native app, own build | no without a paid Apple account | works (free Expo + Firebase accounts) |
| During a Focus / Do Not Disturb | held by iOS unless kaibo is allowed in that Focus | held unless allowed |
| Phone off or offline | delivered when back, if within the notification's lifetime (1 day; reminder 10 min) | same |

Notifications are a convenience: no safety rule depends on one arriving; the Healthchecks e-mail alarms stay.
