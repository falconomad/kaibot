-- 0098: a notification device must be a real push service (audit 7 X7-3, #1673; server half of the Settings device
-- list of PR #1815). Merge and apply AFTER 0097 (the migration chain: 0087 ... 0096, 0097, then this file).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
--
-- Before: 0074's `kb_notify_subscribe` and its table check took any https URL as a Web Push endpoint, with no length
-- limit on the endpoint or the keys. Whoever held the owner's session for a minute could register their own server as
-- "iPhone" and receive every plan, order and safety notification from then on; the Edge Function would also POST to
-- any https host the session named (supabase/functions/notify-send/webpush.ts checks the same list now).
--
-- The push services browsers use, by the host of the subscription's endpoint (each from its vendor's docs, read on
-- 17 Dec 2026):
--   Apple      *.push.apple.com              developer.apple.com, "Sending web push notifications in web apps and
--                                            browsers": "allow access for https://*.push.apple.com"
--   Google     fcm.googleapis.com            developer.chrome.com, "Web Push Interoperability Wins": endpoints
--              android.googleapis.com        https://fcm.googleapis.com/fcm/send/... and, for older subscriptions,
--                                            https://android.googleapis.com/gcm/send/...
--   Mozilla    updates.push.services.mozilla.com   autopush docs (mozilla-services.github.io/autopush-rs/http.html):
--                                            https://updates.push.services.mozilla.com/wpush/v1/...
--   Microsoft  *.notify.windows.com          learn.microsoft.com, WNS firewall allow-list: "*.notify.windows.com, used
--                                            by your cloud service to send notifications to WNS"
-- An endpoint is `https://<one of these hosts>/<path>`: no port, no user-info, no other scheme. At most 1024
-- characters; p256dh and auth at most 200 each (a real p256dh is 87, a real auth 22). The Expo channel keeps 0074's
-- token pattern, with the same 1024 cap.
--
-- What it does:
--   1. `kaibot.notify_push_endpoint_ok(text)` and `kaibot.notify_push_service(text, text)` (immutable helpers).
--   2. Existing devices that are active and outside the list (or over a length cap) are switched off (active = false,
--      last_error says why) and their queued deliveries expire. Nothing is deleted: the owner sees the device in
--      Settings, marked as an unknown service, and removes it there (kb_notify_unsubscribe, unchanged).
--   3. Table check `notify_device_push_service`: an ACTIVE device must pass the rule above (a switched-off one may
--      stay as it is). Validated at once (step 2 leaves no active row that fails it).
--   4. `public.kb_notify_subscribe` re-created: 0074's body, plus the host and length checks with plain errors, plus a
--      safety notification to the owner's OTHER active devices when a device is added (not when one is renewed):
--      "A new device gets kaibo's notifications: "Mac", via Google, ... If it was not you, remove it in Settings."
--
-- Additive: two new functions, one check constraint, one function re-created with the same signature, owner and
-- rights; the only row changes are step 2's (switch off, expire), on kaibot.notify_* tables. No drop, delete or
-- truncate. Any time, also while the engine runs (the engine never reads these). Changes no trading behaviour.
--
-- Check after applying (read-only):
--   select count(*) from pg_constraint where conname = 'notify_device_push_service' and convalidated;  -- 1
--   select count(*) from kaibot.notify_device where active and not kaibot.notify_push_endpoint_ok(endpoint)
--      and channel = 'webpush';                                                                       -- 0
--   select endpoint, active, last_error from kaibot.notify_device where last_error like 'X7-3%';
--      -- any device switched off here (expected: none); the owner removes it in Settings
--   select has_function_privilege('anon', 'public.kb_notify_subscribe(text, text, text, text, text, text[], text, text, text)', 'execute');  -- false

do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 98 then
      raise exception '0098 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- ---------------------------------------------------------------- the rule
create or replace function kaibot.notify_push_endpoint_ok(p_endpoint text) returns boolean
language sql immutable set search_path = '' as $$
  select coalesce(length(p_endpoint) <= 1024
    and p_endpoint ~* ('^https://('
          || '([a-z0-9-]+\.)*push\.apple\.com'
          || '|fcm\.googleapis\.com|android\.googleapis\.com'
          || '|updates\.push\.services\.mozilla\.com'
          || '|([a-z0-9-]+\.)*notify\.windows\.com'
          || ')/[^[:space:]\\]*$'), false)
$$;

-- the push service's name for the owner ("via Apple"); null when unknown
create or replace function kaibot.notify_push_service(p_channel text, p_endpoint text) returns text
language sql immutable set search_path = '' as $$
  select case
    when p_channel = 'expo' then 'the kaibo app'
    when not kaibot.notify_push_endpoint_ok(p_endpoint) then null
    when p_endpoint ~* '^https://([a-z0-9-]+\.)*push\.apple\.com/' then 'Apple'
    when p_endpoint ~* '^https://(fcm|android)\.googleapis\.com/' then 'Google'
    when p_endpoint ~* '^https://updates\.push\.services\.mozilla\.com/' then 'Mozilla'
    when p_endpoint ~* '^https://([a-z0-9-]+\.)*notify\.windows\.com/' then 'Microsoft'
  end
$$;

-- ---------------------------------------------------------------- existing devices outside the rule: off, not deleted
update kaibot.notify_delivery dl set status = 'expired', done_at = now(), error = 'X7-3: not a browser''s push service'
  from kaibot.notify_device d
 where d.id = dl.device_id and dl.status in ('pending', 'sending') and d.active
   and (length(d.endpoint) > 1024 or coalesce(length(d.p256dh), 0) > 200 or coalesce(length(d.auth), 0) > 200
        or (d.channel = 'webpush' and not kaibot.notify_push_endpoint_ok(d.endpoint)));

update kaibot.notify_device d set active = false, updated_at = now(), last_error_at = now(),
       last_error = 'X7-3: not a browser''s push service (or too long); switched off by migration 0098, remove it in Settings'
 where d.active
   and (length(d.endpoint) > 1024 or coalesce(length(d.p256dh), 0) > 200 or coalesce(length(d.auth), 0) > 200
        or (d.channel = 'webpush' and not kaibot.notify_push_endpoint_ok(d.endpoint)));

do $c$
begin
  if not exists (select 1 from pg_constraint where conname = 'notify_device_push_service'
                  and conrelid = 'kaibot.notify_device'::regclass) then
    alter table kaibot.notify_device add constraint notify_device_push_service check (
      not active or (length(endpoint) <= 1024 and coalesce(length(p256dh), 0) <= 200 and coalesce(length(auth), 0) <= 200
                     and (channel <> 'webpush' or kaibot.notify_push_endpoint_ok(endpoint))));
  end if;
end
$c$;

-- ---------------------------------------------------------------- subscribe: the rule, and the other devices are told
create or replace function public.kb_notify_subscribe(p_channel text, p_endpoint text, p_p256dh text, p_auth text,
                                                      p_device text, p_categories text[], p_quiet_from text,
                                                      p_quiet_until text, p_tz text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  uid uuid := (select auth.uid());
  tz text := coalesce(nullif(btrim(p_tz), ''), 'Europe/Berlin');
  added boolean;
  new_id bigint;
  dev record;
  name text;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  perform now() at time zone tz;  -- an unknown time zone fails here, with Postgres' own message
  if length(p_endpoint) > 1024 or length(p_p256dh) > 200 or length(p_auth) > 200 then
    raise exception 'push endpoint or key too long' using errcode = '22023';
  end if;
  if p_channel = 'webpush' and not kaibot.notify_push_endpoint_ok(p_endpoint) then
    raise exception 'not a browser''s push service (Apple, Google, Mozilla or Microsoft)' using errcode = '22023';
  end if;
  if (select count(*) from kaibot.notify_device d where d.user_id = uid and d.endpoint <> p_endpoint) >= 10 then
    raise exception 'at most 10 devices' using errcode = '22023';
  end if;
  if exists (select 1 from kaibot.notify_device d where d.endpoint = p_endpoint and d.user_id <> uid) then
    raise exception 'not authorised' using errcode = '42501';
  end if;
  insert into kaibot.notify_device as d (user_id, channel, endpoint, p256dh, auth, device, categories, quiet_from,
                                         quiet_until, tz)
    values (uid, p_channel, p_endpoint, p_p256dh, p_auth, left(nullif(btrim(p_device), ''), 60),
            coalesce(p_categories, '{plan,reminder,order,summary,safety}'), nullif(p_quiet_from, '')::time,
            nullif(p_quiet_until, '')::time, tz)
    on conflict (endpoint) do update set channel = excluded.channel, p256dh = excluded.p256dh, auth = excluded.auth,
      device = coalesce(excluded.device, d.device), categories = excluded.categories,
      quiet_from = excluded.quiet_from, quiet_until = excluded.quiet_until, tz = excluded.tz, active = true,
      updated_at = now()
    returning d.id, (xmax = 0) into new_id, added;
  if added then
    -- X7-3: a device nobody expected shows up on the owner's other devices at once (safety: past quiet hours)
    select coalesce(d.device, 'A device') into name from kaibot.notify_device d where d.id = new_id;
    for dev in select o.id, o.tz from kaibot.notify_device o where o.user_id = uid and o.active and o.id <> new_id loop
      perform kaibot.notify_emit('device_added:' || new_id || ':' || dev.id, 'safety',
                 'A new device gets kaibo''s notifications',
                 '“' || name || '”, via ' || coalesce(kaibot.notify_push_service(p_channel, p_endpoint), 'an unknown service')
                   || ', added ' || kaibot.notify_when(now(), dev.tz)
                   || '. If it was not you, remove it in Settings > Notifications.',
                 '/settings', 'device_added', null, now() + interval '1 day', now(), dev.id);
    end loop;
    if found then
      perform kaibot.notify_poke();
    end if;
  end if;
  return jsonb_build_object('ok', true);
end $$;

-- ---------------------------------------------------------------- rights
revoke all on function kaibot.notify_push_endpoint_ok(text) from public, anon, authenticated;
revoke all on function kaibot.notify_push_service(text, text) from public, anon, authenticated;
revoke all on function public.kb_notify_subscribe(text, text, text, text, text, text[], text, text, text) from public, anon;
grant execute on function public.kb_notify_subscribe(text, text, text, text, text, text[], text, text, text) to authenticated;
