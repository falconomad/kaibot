# Decision 28: web push goes over standard Web Push with VAPID keys, sent by one Supabase Edge Function

- **Status:** **proposed** by Frontend for Product, 12 Dec 2026 (audit 4, M-7, #1233). The owner's instruction of
  12 Dec ("finish all the frontend tasks") covers building it: it needs no paid service and no new account. The
  dashboard's part is built (section 4); the sender and the database part are Backend-quant's; nothing is sent until
  the owner's steps in section 5 are done. It replaces the two transports that
  were written down without a decision: `docs/design/m13_push_notifications.md` (plain Web Push, VAPID) and
  `docs/ops/monitoring.md` / `docs/ops/cloud_move.md` ("Cloud Monitoring alerts ... with Firebase push").
- **What it changes:** how a notification reaches the owner's phone, for later work. Nothing live: no order, size,
  stop, exit, limit or engine step. Notifications are a convenience: **no safety rule may depend on one arriving**
  (an approval that is never seen expires and nothing is sent, #487).
- **Free only.** Both options below cost nothing at this volume; the choice is about accounts, weight and moving parts.

## 1. The question

One sender and one transport for: a fill, a halt (including "books differ from the broker"), the engine offline in
market hours, a missed send (the daily rule did not send its orders), and later an approval (#487). Receivers: the
installed app on the owner's iPhone first (iOS 16.4 or later, added to the home screen, permission asked from a tap),
desktop browsers second.

## 2. The options

| | A. Standard Web Push with VAPID (RFC 8030, 8291, 8292) | B. Firebase Cloud Messaging (FCM) for the web |
|---|---|---|
| Account | none: the key pair is made locally | a Firebase (Google Cloud) project, a new account for this project |
| Cost | free (the browsers' push services do not charge) | free (FCM has no charge) |
| Code in the app | the browser's own Push API; no SDK; about 1 kB in a lazy chunk | the Firebase JS SDK (messaging), tens of kB, must load on demand: the first load has about 9 kB of headroom (`size-budget.json`) |
| iPhone | Apple's Web Push (`*.push.apple.com`) is this protocol | FCM for Safari delivers through the same Apple Web Push underneath (Firebase blog, Aug 2023) |
| Service worker | `push` and `notificationclick` handlers in `src/pwa/sw.ts` | Firebase's own worker file, or its handlers merged into ours |
| Sender | any HTTPS caller that signs with the VAPID private key (a Deno or Node `web-push` library) | the FCM HTTP v1 API with a Google service-account key |
| Secrets | one VAPID private key | a service-account JSON key, plus the Firebase web config in the build |
| Lock-in | none: one protocol for Chrome, Firefox, Edge and Safari | Google's API and SDK |

## 3. Decision (proposed)

**A: standard Web Push with VAPID.** No new account, no SDK in a bundle that has 9 kB of headroom, one protocol that
every target browser speaks, and on the iPhone it is what FCM would use underneath anyway. Firebase is not needed for
anything else in this project.

**The sender:** one Supabase Edge Function, `push-send` (free tier: 500,000 invocations a month; this needs a few
hundred). It holds the VAPID private key as an Edge Function secret and nothing else. It is called by:
1. `pg_cron` every minute through `pg_net` (both already used here), which reads new engine events of the kinds in
   section 1 since its last run and sends at most one notification per kind and event (fills of one rebalance
   grouped);
2. the heartbeat watcher (`.github/workflows/heartbeat-watch.yml`), for "engine offline in market hours", the case in
   which the engine cannot write an event at all.

The engine is unchanged: outgoing connections only, it never talks to a phone (decision 11). Cloud Monitoring's alert
for January (`docs/ops/cloud_move.md` section 5) calls the same function instead of Firebase; Healthchecks.io e-mail
stays as the second channel.

**Rejected:** B (above); a Vercel cron as the sender (on the free plan a cron runs at most once a day); sending from
the engine (it would hold a push key and open connections to phones' push services, against decision 11).

## 4. What gets built once the steps in section 5 are done (by team)

- **Backend-quant (migration, next free number):** `kaibot.push_subscription` (user, endpoint, p256dh and auth keys,
  kinds switched on, device name, created, last success, last failure), owner-only `kb_push_subscribe`,
  `kb_push_unsubscribe`, `kb_push_list`; a `kaibot.push_sent` table (event id, kind, sent at) so nothing is sent twice;
  the `pg_cron` job. The Edge Function in `supabase/functions/push-send` (QA-Ops reviews the secret's handling).
- **Frontend (`apps/web/`), built (#1233):** Settings > Notifications (`components/PushCard.tsx`, `lib/push.ts`): the
  kinds as checkboxes (halts, books differ, engine offline and missed send on by default; fills and the daily note
  off), "Turn on for this device" asks for permission from that tap and subscribes with `VITE_VAPID_PUBLIC_KEY`; on an
  iPhone it shows only in the home-screen app; without the key or the database update it says "Not set up yet".
  `push` and `notificationclick` in `src/pwa/sw.ts` (the worker still stores nothing but the app shell; only a path
  on this site is opened). It calls `kb_push_subscribe(p_endpoint, p_p256dh, p_auth, p_kinds text[], p_device)`,
  `kb_push_unsubscribe(p_endpoint)` and `kb_push_list()` (#1376; rows: endpoint, device, kinds, created_at, last_ok,
  last_error). No amount, ticker or pot value on the lock screen.
- **QA-Ops:** the watcher's call, the weekly synthetic notification as the check, `docs/ops/monitoring.md` and
  `docs/ops/cloud_move.md` changed from "Firebase push" to this record.

## 5. What the owner must do (nothing can be built before steps 1 to 3)

1. **Make the key pair on the Mac** (no account): `npx web-push generate-vapid-keys`. Keep the private key in
   `~/Projects/kaibot-secrets` only; never in the repo, an issue or a chat.
2. **Store the private key** as a Supabase Edge Function secret (`supabase secrets set VAPID_PRIVATE_KEY=...` and
   `VAPID_SUBJECT=mailto:<the owner's address>`), and **the public key** in Vercel as `VITE_VAPID_PUBLIC_KEY`
   (Production). Agents may not set production secrets.
3. **Confirm this record** (A, the Edge Function sender, the kinds and which are on by default; proposal: halts,
   books differ, engine offline and missed send on; fills off).
4. After the build: apply the migration and deploy the function (Product, outside 09:30-16:00 ET), then on the
   iPhone open the installed app (signed in, M-3 and M-8), Settings > Notifications, allow, and check that a test
   notification, a halt and a missed send arrive.

## 6. Limits, said plainly

- A notification can be late or lost (the phone off, Focus mode, the push service's own queue). That is why nothing
  is decided by one and why e-mail stays.
- iOS removes the subscription if the installed app is deleted or its storage is evicted (M-8); the Settings row
  shows the devices and their last success, so a silent loss is visible there.

## 7. Amendment (lane notify, 12 Dec 2026, owner's request of 12 Dec 20:37 Berlin; #1400)

Built as recorded (A, one Edge Function `notify-send`, pg_cron and pg_net), with three changes the owner's request
asks for or that remove a step: (1) the kinds are the owner's: plan, reminder, each order, summary and safety, all on
by default, with tickers and amounts in the text; (2) the VAPID key pair is kept as section 5 has it (made once
outside the repo, the private half only as the Edge Function secret `VAPID_PRIVATE_KEY`, the public half as
`VAPID_PUBLIC_KEY` there and `VITE_VAPID_PUBLIC_KEY` in Vercel; no Vault, nothing of the private key in the database),
and the sender reports its public key to the database so the app refuses to subscribe with a different one; (3) the native app (Expo push) is served by the same
sender. Details, the deploy and the owner's phone steps: `docs/ops/notifications.md`.
