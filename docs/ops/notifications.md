# Push notifications on the owner's phone

Owner's request, 12 Dec 2026: a push notification for every buy and sale, and the plan before the orders go out.
Built by lane notify (#1233 M-7, #1376) on decision 28 (`docs/decisions/28_web_push_transport.md`: standard Web Push
with VAPID, one Supabase Edge Function as sender) and lane web2's first card (#1379). Free only, no app store, no paid account. Changes no trading behaviour.

What changed against decision 28: the owner asked for every order with its ticker and price, so tickers and amounts
are shown on the lock screen (decision 28 proposed none); the VAPID key pair stays as decision 28 section 5 has it (private key only as an Edge Function secret, public key in Vercel), with one check added: the sender reports its public key to the database, so the app refuses to subscribe with a different one; every kind is on by default; there is a test button.

## What she gets

| Kind (Settings switch) | When | Example | Tap opens |
|---|---|---|---|
| Plan | as soon as the decision is journalled (`multi_day_decision`), usually the night before | **Plan for Wed 16 Dec, 21:50 (15:50 ET)** · Sell 2 (PFE, BIIB), buy up to 3 (COST, …). | Activity |
| Reminder | 10 minutes before the send window (the session's close less 10 minutes; early closes from the calendar) | **Orders go out in 10 minutes: 2 sells, up to 3 buys** · At 21:50 (15:50 ET). Sell PFE, BIIB; buy COST, … | Activity |
| Each order | when the order's outcome is final: all shares filled, or the engine says it expired, or the close + 20 min | **Bought 6 COST at $912.40** · **Sold 140 PFE at $28.38 · ▼ −$17.35** · **Bought 26 of 48 APA at $45.54** (22 not filled: …) · **Sale of 140 PFE not filled** (the broker refused it: …) · **Buy of COST not sent** (held back before sending: …) | Activity |
| Summary | when every order of the send is final (or the close + 25 min) | **Orders done: 2 sold, 3 bought, all filled** | Activity |
| Rule test (`rule_test`, migration 0101, #1622) | when the runner finishes the test, or the final check, of a rule the owner made, or could not run it; since 0133 (R38-APP-1) also the past test of a rule made in the builder: its newest version, once, unless the rule was deleted | **Your rule's test is in** · “Calm momentum” did not pass its test. Open it to see why. | the rule's page |
| A profile's trades (`notify_trades` of a Custom profile, off by default, migration 0120; no switch in Settings) | main run: after the summary, only on phones with "Each order" off, where it takes the summary's place; side run: once the evening job has recorded the session | **“Calm”: 2 bought, 1 sold** · Wed 9 Dec. Bought COST, KO. Sold PFE. · **Simulated side run “Bold”: 2 bought** | Activity, or the side run |
| Safety (on by default, also in quiet hours) | a halt; the daily stop and kaibo's own pause after three of them (0127, from their `halt` row, once each); a critical engine event (books differ or the broker cannot be read: since 0127 once while the same difference goes on unchanged and once more after 24 hours of it, not at each recheck; another amount or stock, and one that is back after a gap or an accept, are said; when every difference holds only its own stock's buys (a split the paper account has not applied, a fill not booked, a fill kaibo did not place) it names the stock and says that only its buys wait; sale refused all window, due sale not sent, watchdog sold, account restricted, ...); the comparison at the close only when it found something not yet said and not accepted (0128; an accept counts while every close since then found the same difference, and is over once it healed: the engine of 28 Dec 2026 on says so itself, `reconcile_expired`; what cannot be read is never taken as accepted; one made at the Mac's command line leaves no event, so those closes are said); a run on a retired rule, once a run (0128); a stop loss or take profit that could not be checked two evenings in a row, with the stocks, once for as long as it lasts, and a run that ended before a merger or a spin-off could be checked, once, opening on that run (0128); a last-resort stop's sale; kaibo not running in market hours, once for each outage and at most once in 30 minutes (0130) | **Halted: kaibo stopped new buys** · **Last-resort stop sold 4 TSLA at $361.00 · ▼ −$204.62** · **kaibo is not running** | Safety |
| Safety, since 0112 (#2090): once per cause and day | the daily prices held for a person or past their deadline; a decision never taken; and, held back until the quiet hours end: a failed fetch, a failed nightly job on the Mac (backup and others), the Mac's alarms being off | **Daily prices are on hold: a person has to look** · **A decision was never taken** · **Last night's backup failed** | Safety |

- Buys in the plan: the decision journals the ranked buy candidates (up to 60), not the buys. The plan names only as
  many as there are free places (`kaibot.notify_config.max_names`, 30 as in `config/profiles.yaml`, or the run's own
  rule's "at most N stocks" when that is fewer, 0127; less the stocks kept) and says "up to": cash can make it fewer (4 Dec: 24 free places, 20 bought). The order notifications and the
  summary say what was really bought.
- Everything is to be sold (0131, R23-APP-1): while "Sell everything" or a new run waits (pressed after the close it waits for the
  open), the plan names no stocks: **Plan for Wed 30 Dec: no buys as it stands** · You asked kaibo to sell everything. While that
  waits, this run buys nothing. It says what was asked, not what will be: when the command is refused, the reminder names the
  orders that go out. Of a run that has ended: **No orders on Wed 30 Dec: the run has ended**. A plan that was sent before the
  press stays as it was. A paused run's plan says that no buy goes out until you resume.
- A limit holds a buy back (0133, R30-APP-1): the plan and the reminder take out a buy that a limit already holds back at the
  close of the decision (stocks or a sector above their limit, no cash apart from the reserve) and say so: "COST is not bought
  while stocks are 53% of the pot and the limit is 30%." After the orders the summary, or "No orders went out", says each
  reason the engine wrote (`multi_day_plan`.`sizing.left_out`): "Not bought: COST. Stocks were 53% of the pot, the limit is
  30%." A limit that is only nearly reached is said afterwards. In a week in which the rule adjusts its sizes (every second
  one; a Custom rule with "Bring sizes back in line" or "Hold half" at every decision) the trims go first and can make room:
  then no buy is called off, and the plan and the reminder say "Buy up to 1 (COST) as far as the size changes make room."
- kaibo down ten minutes before the orders (0133, R37-APP-1): the reminder says **Orders are due in 10 minutes and kaibo is not
  running** · At 21:50 (15:50 ET). Sell PFE; buy COST. Nothing goes out until kaibo is back. After a planned stop: "and kaibo is stopped".
- A run that its own end line ended after the decision (0134, R46-WEB-1) has no reminder and no "No orders went out": the end itself was said
  when it happened (**The experiment ended**), and the engine sold everything then.
- A decision caught up after its own send window (0133, R37-APP-2): **Late plan of Wed 30 Dec, for Thu 31 Dec, 21:50 (15:50 ET)**.
  It is delivered for a day from then. The late day has no reminder.
- Sales in the plan (0127, R16-ENGINE-1): the decision's own sales and the ones the rule's lines (stop loss, take profit,
  longest hold) decided that evening (`multi_day_price_exit`). A decision with nothing to name says "Nothing to sell or
  buy on <day>": sizes may still be adjusted at the close. A sale by such a line on a day without a decision has no plan
  notification (its order and the summary say it).
- Times: her time first, US market time in brackets (content guide section 4), from `kaibot.notify_config.tz`
  (Europe/Berlin).
- A sale's gain or loss is against the book's average cost at the last close before the sale
  (`kaibot.ledger_position`, as the Closed list computes it), before fees.
- Partial fills are folded into the order's one notification. A fill that arrives after the final word (the engine
  was down at the close) sends one "Update: ..." that replaces it on the phone (same tag).
- A large send means many notifications: up to one per order, so up to 54 on a Wednesday. Settings says so; turning
  "Each order" off keeps the summary.
- Quiet hours (optional, per device, her time): everything but safety waits until they end; a reminder that would
  arrive after its send is dropped. They follow the device's own time zone: after travelling, the app sends the settings again
  with the new zone when it starts or comes to the front there (R25-APP-2); until it is opened there, the old zone stands. The
  times written in the texts do not follow the device: they are `kaibot.notify_config.tz` (see Times).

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
- Keys: two Edge Function secrets of `notify-send`: `VAPID_PUBLIC_KEY` (87 characters, URL-safe base64) and
  `VAPID_PRIVATE_KEY` (43 characters, or the private JWK); `VAPID_SUBJECT` is optional (default: the dashboard's
  https address). The private key is never printed, logged, committed, posted or in the database. The same public key
  goes to Vercel as `VITE_VAPID_PUBLIC_KEY`. The sender writes its public key (only that) to
  `kaibot.notify_config.vapid_public` on every run (`kb_notify_sender_key`): the app uses it when Vercel has none, and
  refuses to subscribe ("the app and the notification sender use different keys") when the two differ. Expo needs no
  key.
- `notify-send` is deployed with JWT verification off: it takes no input and only drains what the database has
  already queued, with its own service key, so a stray call sends nothing that was not due.
- Which run (migration 0124, R8-APP-1): the rows of `kaibot.notify_send` and `kaibot.notify_order` and the messages' keys
  hold the rule and the run (`trend_momentum#57`), and an address of Activity names it (`/activity?run=57`). A run that is
  over, or is being sold, gets no reminder; a paused one gets "Buying is paused", and one whose buys the engine holds back
  (its heartbeat's `entry_block`: a safety stop, the daily stop, a difference with the broker, a check) "Buying is stopped".
  A buy that is held back is said on the plan's own day; a later day on which it is tried again and held back for the
  same reason is silent, another reason is said. A side run that the evening job ended at
  its end line is said once (`side-ended:<id>`, category Summary, so it waits for the end of the quiet hours).
- kaibo not running (0130, R19-APP-1): the key has the last check-in's time, so a second outage on the same day is said too. An
  outage is over when a check-in says that kaibo runs (not `starting`, `preparing`, `stopped` or `error`): stale, failing at every
  pass and stale again is one outage. At most one in 30 minutes; one that is held back and still goes on is said then. An engine
  that fails at every pass, or has no check-in at all, is said once a day at most. "Orders are due and kaibo is not running" is
  said for each outage in the ten minutes before the close, without the half hour. An outage that goes on into the next trading
  day is said again then.
- Alarm (migration 0102, audit 6 B6-7, #1588): the dead-man's Healthchecks check gets `/fail` while
  `kaibot.notify_outbox` has a row with an error in the last 24 h (that notification was lost) or a delivery has been
  `pending` for more than 15 minutes (notify-send is not draining: down, or its secrets missing). The ping names the
  counts only. Read it: `select kaibot.notify_path_state(now());`; the row: `select id, event_id, type, done_at, error
  from kaibot.notify_outbox where error is not null order by id desc limit 5;`. It clears by itself once the sender
  drains and 24 h after the last outbox error.
- What the engine does not journal (engine issues for after the 16 Dec release): the order's fees per fill (the gain
  is before fees); the realised gain of a sale (computed from the ledger's average cost here); a withheld or skipped
  item's side (taken from the plan: a sale is never withheld).

## Deploy (Product, outside 09:30-16:00 ET, before Tue 15 Dec's decision)

1. Apply `migrations/0074_push_notifications.sql` (docs/ops/migrations_pending.md, step 61) and run its checks.
2. Make the VAPID key pair once, where nobody else sees it (the owner's Mac): `npx web-push generate-vapid-keys`.
   Store both halves as Edge Function secrets (Supabase dashboard > Edge Functions > Secrets, or the Supabase
   connector's secret prompt, where the value is typed into the dashboard and never passes through an agent):
   `VAPID_PUBLIC_KEY` = the public key, `VAPID_PRIVATE_KEY` = the private key. Keep no other copy (or only in
   `~/Projects/kaibot-secrets`).
3. Deploy the Edge Function `supabase/functions/notify-send` (index.ts and webpush.ts), JWT verification off.
4. Set the caller secret (below), then call it once as the database does: `select kaibot.notify_poke();` in the SQL
   editor; the function's log shows one call answered 200 (a plain `curl -X POST` gets 401).
   Check: `select vapid_public is not null from kaibot.notify_config;` true. (An error `VAPID_PUBLIC_KEY or
   VAPID_PRIVATE_KEY is not set` in the function's logs: step 2 is missing.)
5. Vercel, Production: `VITE_VAPID_PUBLIC_KEY` = `select vapid_public from kaibot.notify_config;` (public, safe to
   copy), then redeploy. Optional: without it the app uses the database's copy.
6. Settings > This device > Notifications then offers "Turn on for this device".

### Caller secret (A6-12, #1587; owner or Product, after migration 0095)

**Do this before the next deploy of `notify-send`.** The version in the repository since the owner's audit (Dec 2026)
refuses every call while its secret is not set, so without these steps **no push goes out** (the version before it
answered every call then; each call also marked "the sender is running"). Make one random value where nobody else sees it (`openssl rand -hex 32`), then:
1. Vault: `select vault.create_secret('<value>', 'kaibot_notify_send_secret');` (the poke sends it from the next
   minute on, as the header `x-kaibot-notify-secret`; the function ignores it until step 2).
2. Edge Function secret `NOTIFY_SEND_SECRET` = the same value, then redeploy `notify-send`. From then on a call
   without the header answers 401 and touches nothing.
Check: a plain `curl -X POST .../functions/v1/notify-send` answers 401; a test notification from Settings still
arrives. If it does not, the function's log says `NOTIFY_SEND_SECRET is not set`, or the two values differ: set both
again to one new value. Deleting the secret stops every push; it does not open the function again.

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
