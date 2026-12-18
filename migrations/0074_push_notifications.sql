-- 0074: push notifications on the owner's phone (owner's request of 12 Dec 2026; #1233 M-7, #1376; decision 27/28).
--
-- Status (applied or pending): docs/ops/migrations_pending.md. Design and the owner's phone steps:
-- docs/ops/notifications.md.
--
-- What the owner gets, from what the engine ALREADY journals in kaibot.event (the engine is not changed by a byte):
--   plan      as soon as the decision is journalled (`multi_day_decision`): "Plan for Wed 16 Dec, 21:50 (15:50 ET)",
--             "Sell 2 (PFE, BIIB), buy up to 3 (COST, …)."
--   reminder  10 minutes before the send window (the decision's fill session, its close from
--             kaibot.market_calendar_exception, less 10 minutes): "Orders go out in 10 minutes: 2 sells, up to 3 buys".
--   order     one per order, when its outcome is final (`multi_day_orders` + every `multi_day_fill` of it, partial
--             fills folded in; `multi_day_unfilled` or the close + 20 minutes ends it): "Bought 6 COST at $912.40",
--             "Sold 140 PFE at $28.38 · ▼ −$17.35" (the gain or loss against the book's average cost of the last
--             close before the sale, kaibot.ledger_position, as the Closed list computes it; before fees). A refused,
--             held-back or unfilled order says so and why. A fill that arrives after the final word sends an update.
--   summary   once per send, when every order of it is final (or the close + 25 minutes): "Orders done: 2 sold,
--             3 bought, all filled".
--   safety    a halt and the other critical engine events (`event_names.py`: halt, multi_day_error incl. the unsent
--             due sale `sale_unsent`, multi_day_sale_refused, watchdog_flatten, ledger_mismatch, reconcile_blocked,
--             account_*, engine_degraded_start, multi_day_book_ended, daily_bars_off_session), a fail-safe stop's
--             sale (a `multi_day_fill` with purpose `stop`: "Last-resort stop sold 4 TSLA at $361.00 · ▼ −$204.62"),
--             and the engine silent in market hours (kaibot.engine_liveness of 0057: stale, error or missing).
--
-- How (never slows or breaks the engine's event writes):
--   1. An AFTER INSERT trigger on kaibot.event, only for the event types above (its WHEN clause: no call at all for
--      the others), appends ONE small row (event id, type, time) to kaibot.notify_outbox. Inside an exception block
--      with a 250 ms lock timeout: any error is swallowed and logged as a WARNING, never raised, so a broken or
--      locked outbox can never fail or hold the event insert (tests/test_push_notifications_sql.py). No HTTP in it.
--   2. pg_cron job `kaibot_notify_tick` (every minute) runs kaibot.notify_tick(): it reads the outbox, keeps the
--      state of each order and send (kaibot.notify_order, kaibot.notify_send), writes the notifications
--      (kaibot.notify_message, one kaibot.notify_delivery per device), and, when something is due to go out, pokes
--      the sender through pg_net (asynchronous; the Edge Function's URL is kaibot.notify_config.sender_url).
--   3. The Edge Function `notify-send` (supabase/functions/notify-send) claims the due deliveries with the service
--      key (kb_notify_claim), sends them (standard Web Push with VAPID to the installed web app, or Expo's free push
--      service to the native app), and reports back (kb_notify_report). It has no input: a call only drains the
--      queue. Its VAPID key pair is two Edge Function secrets (VAPID_PUBLIC_KEY, VAPID_PRIVATE_KEY; made once in a
--      workspace, never printed or committed); the app subscribes with the same public key (VITE_VAPID_PUBLIC_KEY in
--      Vercel). The sender writes its public key to kaibot.notify_config on each run (kb_notify_sender_key), so the
--      app can show when the two differ. Nothing of the private key is in the database.
--   Dry run: `update kaibot.notify_config set dry_run = true;` writes every would-be notification (message and
--   delivery rows, status 'dry_run') and sends nothing. A test notification (kb_notify_test) is always sent.
--
-- Owner-only: devices belong to the owner (kaibot.is_owner()); the kb_notify_* functions for the app follow 0067's
-- pattern (security definer, empty search_path, owner check, revoked from public and anon). The sender's functions
-- are granted to service_role only. No table is readable by anon or authenticated.
--
-- Additive: new tables, functions, one trigger on kaibot.event (AFTER INSERT, append-only rule untouched) and one cron
-- job. No drop, delete of existing rows, truncate or alter of an existing table. Any time, also while the engine runs.
--
-- Check after applying (read-only):
--   select jobname, schedule, command from cron.job where jobname = 'kaibot_notify_tick';
--     -- kaibot_notify_tick | * * * * * | select kaibot.notify_tick()
--   select tgname from pg_trigger where tgrelid = 'kaibot.event'::regclass and tgname = 'event_notify_outbox';  -- 1 row
--   select sender_url, dry_run from kaibot.notify_config;      -- https://<project>.supabase.co/functions/v1/notify-send | f
--   select has_function_privilege('anon', 'public.kb_notify_test(text)', 'execute');                        -- false
--   select has_function_privilege('authenticated', 'public.kb_notify_claim(int)', 'execute');               -- false
--   select has_table_privilege('authenticated', 'kaibot.notify_device', 'select');                         -- false
--   select kaibot.notify_tick();                       -- {"outbox": 0, ...}; after the next event: the outbox drains

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 74 then
      raise exception '0074 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

-- ---------------------------------------------------------------- tables
create table if not exists kaibot.notify_config (
  id boolean primary key default true check (id),
  dry_run boolean not null default false,
  sender_url text,                      -- the Edge Function, poked through pg_net; null: nothing is poked
  tz text not null default 'Europe/Berlin',  -- the owner's time first in every text, ET in brackets
  -- the rule's most names (config/profiles.yaml `max_names`, the pre-registration: 30). The decision journals the ranked
  -- buy CANDIDATES (up to 60), not the buys: the plan names at most the free places (max_names less the stocks kept)
  -- and says "up to", since cash can still make it fewer. The orders and the summary say what was really bought.
  max_names int not null default 30 check (max_names between 1 and 200),
  vapid_public text,                    -- the sender's public key, written on each run (a check for the app)
  vapid_subject text not null default 'https://kaibot-zeta.vercel.app',
  last_claim_at timestamptz,            -- the sender's last run (Settings shows whether it is running)
  last_poke_at timestamptz
);
insert into kaibot.notify_config (id, sender_url)
  values (true, 'https://dosdkdlxejqynbgkjhup.supabase.co/functions/v1/notify-send') on conflict (id) do nothing;

create table if not exists kaibot.notify_outbox (
  id bigint generated always as identity primary key,
  event_id bigint not null,
  type text not null,
  ts timestamptz not null,
  queued_at timestamptz not null default now(),
  done_at timestamptz,
  error text
);
create index if not exists notify_outbox_todo on kaibot.notify_outbox (id) where done_at is null;

create table if not exists kaibot.notify_device (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  channel text not null check (channel in ('webpush', 'expo')),
  endpoint text not null unique,        -- the Web Push endpoint, or the Expo push token
  p256dh text,
  auth text,
  device text,
  categories text[] not null default '{plan,reminder,order,summary,safety}',
  quiet_from time,
  quiet_until time,
  tz text not null default 'Europe/Berlin',
  active boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  last_ok timestamptz,
  last_error text,
  last_error_at timestamptz,
  check (categories <@ array['plan', 'reminder', 'order', 'summary', 'safety']::text[]),
  check (channel <> 'webpush' or (endpoint ~ '^https://[^[:space:]]+$' and p256dh is not null and auth is not null)),
  check (channel <> 'expo' or endpoint ~ '^Expo(nent)?PushToken\[[^][:space:]]+\]$')
);

create table if not exists kaibot.notify_send (     -- one per decision: its reminder
  strategy text not null,
  session date not null,                -- the fill session (the day the orders go out)
  decision_event_id bigint,
  send_at timestamptz,                  -- the window's start (the close less 10 minutes); null: no session that day
  close_at timestamptz,
  sells text[] not null default '{}',
  buys text[] not null default '{}',
  held int,
  primary key (strategy, session)
);

create table if not exists kaibot.notify_order (    -- one per stock and side of a send (or a fail-safe stop's sale)
  strategy text not null,
  session date not null,
  symbol text not null,
  side text not null check (side in ('buy', 'sell')),
  run_id bigint,
  purpose text,
  ordered numeric,                      -- the order's shares (the largest of its attempts)
  coids text[] not null default '{}',
  state text,                           -- the last state the engine said (accepted, rejected, expired, ...)
  reason text,                          -- the broker's or the engine's reason, when it said one
  held_back text,                       -- withheld or skipped before it was sent, and why
  filled numeric not null default 0,
  value numeric not null default 0,     -- sum of shares x price of the fills
  last_fill_ts timestamptz,
  unfilled_seen boolean not null default false,
  final_at timestamptz,
  final_filled numeric,
  primary key (strategy, session, symbol, side)
);

create table if not exists kaibot.notify_message (
  id bigint generated always as identity primary key,
  key text not null unique,             -- one notification per fact (plan:<rule>:<day>, order:..., safety:<event>)
  category text not null check (category in ('plan', 'reminder', 'order', 'summary', 'safety', 'test')),
  title text not null,
  body text not null default '',
  url text not null default '/' check (url ~ '^/[^/]'  or url = '/'),
  tag text,
  source_event_id bigint,
  created_at timestamptz not null default now(),
  expires_at timestamptz,
  dry_run boolean not null default false
);

create table if not exists kaibot.notify_delivery (
  id bigint generated always as identity primary key,
  message_id bigint not null references kaibot.notify_message(id) on delete cascade,
  device_id bigint not null references kaibot.notify_device(id) on delete cascade,
  status text not null check (status in ('pending', 'sending', 'sent', 'failed', 'gone', 'dry_run', 'expired')),
  not_before timestamptz not null default now(),   -- quiet hours: held until they end (safety never waits)
  attempts int not null default 0,
  claimed_at timestamptz,
  done_at timestamptz,
  http_status int,
  error text,
  unique (message_id, device_id)
);
create index if not exists notify_delivery_due on kaibot.notify_delivery (not_before) where status = 'pending';

do $$
declare t text;
begin
  foreach t in array array['notify_config', 'notify_outbox', 'notify_device', 'notify_send', 'notify_order',
                           'notify_message', 'notify_delivery'] loop
    execute format('alter table kaibot.%I enable row level security', t);
    execute format('revoke all on table kaibot.%I from public, anon, authenticated', t);
  end loop;
end $$;

-- ---------------------------------------------------------------- the trigger: one small row, never an error
create or replace function kaibot.notify_enqueue() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  begin
    perform set_config('lock_timeout', '250ms', true);  -- undone with the block's own subtransaction on any error
    insert into kaibot.notify_outbox (event_id, type, ts) values (new.id, new.type, new.ts);
    perform set_config('lock_timeout', '0', true);
  exception when others then
    raise warning 'kaibot.notify_enqueue: event % (%) not queued for notifications: %', new.id, new.type, sqlerrm;
  end;
  return null;
end $$;
revoke all on function kaibot.notify_enqueue() from public, anon, authenticated;

create or replace trigger event_notify_outbox after insert on kaibot.event for each row
  when (new.type in ('multi_day_decision', 'multi_day_orders', 'multi_day_fill', 'multi_day_unfilled', 'halt',
                     'multi_day_error', 'multi_day_sale_refused', 'watchdog_flatten', 'ledger_mismatch',
                     'reconcile_blocked', 'account_not_clean', 'account_restricted', 'engine_degraded_start',
                     'multi_day_book_ended', 'daily_bars_off_session'))
  execute function kaibot.notify_enqueue();

-- ---------------------------------------------------------------- words, numbers and times (docs/design/content_guide.md)
-- money: dollar sign, thousands comma, two decimals, the true minus sign
create or replace function kaibot.notify_money(x numeric) returns text
language sql immutable set search_path = '' as $$
  select case when x is null then null
              else case when x < 0 then '−' else '' end || '$' || to_char(abs(round(x, 2)), 'FM999,999,999,990.00') end
$$;
-- a change in money: sign and arrow, never colour alone
create or replace function kaibot.notify_change(x numeric) returns text
language sql immutable set search_path = '' as $$
  select case when x is null then null
              when round(x, 2) < 0 then '▼ ' || kaibot.notify_money(x)
              else '▲ +' || kaibot.notify_money(x) end
$$;
-- shares: whole numbers plain, fractions without trailing zeros
create or replace function kaibot.notify_qty(x numeric) returns text
language sql immutable set search_path = '' as $$
  select case when x is null then null when x = trunc(x) then trunc(x)::bigint::text else trim_scale(x)::text end
$$;
-- "Wed 16 Dec"
create or replace function kaibot.notify_day(d date) returns text
language sql immutable set search_path = '' as $$
  select to_char(d, 'Dy FMDD Mon')
$$;
-- "Wed 16 Dec, 21:50 (15:50 ET)": the owner's time first, US market time in brackets
create or replace function kaibot.notify_when(t timestamptz, tz text default 'Europe/Berlin') returns text
language sql stable set search_path = '' as $$
  select to_char(t at time zone tz, 'Dy FMDD Mon, HH24:MI') || ' (' || to_char(t at time zone 'America/New_York', 'HH24:MI') || ' ET)'
$$;
-- "21:50 (15:50 ET)"
create or replace function kaibot.notify_clock(t timestamptz, tz text default 'Europe/Berlin') returns text
language sql stable set search_path = '' as $$
  select to_char(t at time zone tz, 'HH24:MI') || ' (' || to_char(t at time zone 'America/New_York', 'HH24:MI') || ' ET)'
$$;
-- "PFE, BIIB" or "MPC, APA, A, ULTA, PSX, TMO, …"
create or replace function kaibot.notify_names(xs text[], n int default 6) returns text
language sql immutable set search_path = '' as $$
  select array_to_string(xs[1:n], ', ') || case when coalesce(cardinality(xs), 0) > n then ', …' else '' end
$$;
-- "1 sell" / "2 sells"
create or replace function kaibot.notify_count(n int, one text, many text) returns text
language sql immutable set search_path = '' as $$
  select n || ' ' || case when n = 1 then one else many end
$$;
-- a session's close (kaibot.market_calendar_exception, 0017; 16:00 ET otherwise); null: no session that day
create or replace function kaibot.notify_close_at(d date) returns timestamptz
language sql stable security definer set search_path = '' as $$
  select case when extract(isodow from d) > 5 then null
              when x.day is not null and x.close_et is null then null
              else (d + coalesce(x.close_et, time '16:00')) at time zone 'America/New_York' end
    from (select 1) one left join kaibot.market_calendar_exception x on x.day = d
$$;
create or replace function kaibot.notify_clip(s text, n int) returns text
language sql immutable set search_path = '' as $$
  select case when s is null then null
              when length(btrim(regexp_replace(s, '\s+', ' ', 'g'))) <= n then btrim(regexp_replace(s, '\s+', ' ', 'g'))
              else left(btrim(regexp_replace(s, '\s+', ' ', 'g')), n - 1) || '…' end
$$;

-- ---------------------------------------------------------------- writing one notification
-- One message per key (a second call with the same key does nothing), one delivery per active device of the owner
-- that has the category on. Quiet hours hold every category but safety (and the test) until they end.
create or replace function kaibot.notify_emit(p_key text, p_category text, p_title text, p_body text, p_url text,
                                               p_tag text, p_event bigint, p_expires timestamptz,
                                               p_now timestamptz default null, p_device bigint default null)
returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  dry boolean := coalesce((select c.dry_run from kaibot.notify_config c), false) and p_category <> 'test';
  mid bigint;
begin
  insert into kaibot.notify_message (key, category, title, body, url, tag, source_event_id, created_at, expires_at, dry_run)
    values (p_key, p_category, kaibot.notify_clip(p_title, 120), coalesce(kaibot.notify_clip(p_body, 300), ''),
            coalesce(p_url, '/'), p_tag, p_event, t, p_expires, dry)
    on conflict (key) do nothing returning id into mid;
  if mid is null then
    return null;
  end if;
  insert into kaibot.notify_delivery (message_id, device_id, status, not_before)
  select mid, d.id, case when dry then 'dry_run' else 'pending' end,
         case when p_category in ('safety', 'test') or d.quiet_from is null or d.quiet_until is null
                   or d.quiet_from = d.quiet_until then t
              when (d.quiet_from < d.quiet_until and lt >= d.quiet_from and lt < d.quiet_until)
                or (d.quiet_from > d.quiet_until and (lt >= d.quiet_from or lt < d.quiet_until))
                then case when ((t at time zone d.tz)::date + d.quiet_until) at time zone d.tz > t
                          then ((t at time zone d.tz)::date + d.quiet_until) at time zone d.tz
                          else ((t at time zone d.tz)::date + 1 + d.quiet_until) at time zone d.tz end
              else t end
    from kaibot.notify_device d
    cross join lateral (select (t at time zone d.tz)::time as lt) l
   where d.active and d.user_id in (select o.user_id from kaibot.owner o)
     and (p_device is null or d.id = p_device)
     and (p_category = 'test' or p_category = any (d.categories));
  return mid;
end $$;

-- ---------------------------------------------------------------- one engine event
create or replace function kaibot.notify_session_of(p_coid text, p_ts timestamptz) returns date
language sql immutable set search_path = '' as $$
  -- the rule's own orders name their session (kb<run>-<rule>-<SYM>-<YYYYMMDD>-<side>-<n>); a fail-safe stop's id
  -- names the day it was placed, so its sale counts on the day it filled (ET)
  select coalesce(to_date(substring(p_coid from '-(\d{8})-(?:buy|sell)-\d+$'), 'YYYYMMDD'),
                  (p_ts at time zone 'America/New_York')::date)
$$;

create or replace function kaibot.notify_safety_text(p_type text, p jsonb, out title text, out body text)
language plpgsql immutable set search_path = '' as $$
declare
  step text := p->>'step';
begin
  title := case p_type
    when 'halt' then 'Halted: kaibo stopped new buys'
    when 'multi_day_sale_refused' then 'The broker refused a sale all through the send window'
    when 'watchdog_flatten' then 'The watchdog sold the holdings'
    when 'ledger_mismatch' then 'Books differ from the broker'
    when 'reconcile_blocked' then 'Books differ from the broker: new buys stopped'
    when 'account_not_clean' then 'Paper account not clean'
    when 'account_restricted' then 'The paper account is restricted at the broker'
    when 'engine_degraded_start' then 'kaibo started without its database: selling only'
    when 'multi_day_book_ended' then 'The rule reached its stop line: the experiment ended'
    when 'daily_bars_off_session' then 'Daily prices may include trades outside the session'
    when 'multi_day_error' then case step
      when 'sale_unsent' then coalesce(p->>'count', '') || ' due sale' || case when p->>'count' = '1' then '' else 's' end
                              || ' not sent in the window'
      when 'send_window_over' then 'The send window ended before every order went out'
      when 'pass_cap' then 'Some buys were held back: the send reached its cap'
      when 'presend_quotes' then 'Some prices could not be read before the send'
      else 'A step of the daily rule failed: no orders sent' end
    else replace(p_type, '_', ' ') end;
  body := case p_type
    when 'halt' then coalesce(p->>'reason', p->>'kind', '')
    when 'multi_day_sale_refused' then
      coalesce((select string_agg(s->>1, ', ') from jsonb_array_elements(case when jsonb_typeof(p->'sales') = 'array'
                then p->'sales' else '[]'::jsonb end) s), '') || '. ' || coalesce(p->>'action', '')
    when 'multi_day_error' then case step
      when 'sale_unsent' then coalesce((select string_agg(s->>1, ', ') from jsonb_array_elements(
                case when jsonb_typeof(p->'sales') = 'array' then p->'sales' else '[]'::jsonb end) s) || '. ', '')
                || 'They are sent at the next session''s window.'
      else coalesce(p->>'error', '') || coalesce('. ' || (p->>'action'), '') end
    else coalesce(p->>'action', p->>'reason', p->>'error', p->>'why', '') end;
  body := regexp_replace(body, '<[^>]*>', ' ', 'g');  -- a broker's HTML error page says nothing on a lock screen
end $$;

create or replace function kaibot.notify_handle(p_event bigint, p_now timestamptz default null) returns text
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  tz text := coalesce((select c.tz from kaibot.notify_config c), 'Europe/Berlin');
  e record;
  p jsonb;
  rule text;
  d date;
  sells text[];
  buys text[];
  s_at timestamptz;
  c_at timestamptz;
  x jsonb;
  sym text;
  sd text;
  q numeric;
  title text;
  body text;
begin
  select ev.id, ev.ts, ev.type, ev.payload, ev.run_id into e from kaibot.event ev where ev.id = p_event;
  if not found then
    return 'gone';
  end if;
  p := e.payload;
  rule := coalesce(p->>'strategy', '');

  if e.type = 'multi_day_decision' then
    if coalesce((p->>'decides')::boolean, true) is false or p->>'fill_session' is null then
      return 'no decision';
    end if;
    d := (p->>'fill_session')::date;
    sells := coalesce((select array_agg(k.k order by k.o) from jsonb_object_keys(
               case when jsonb_typeof(p->'sell') = 'object' then p->'sell' else '{}'::jsonb end) with ordinality k(k, o)), '{}');
    buys := coalesce((select array_agg(b order by o) from jsonb_array_elements_text(
               case when jsonb_typeof(p->'buy_candidates') = 'array' then p->'buy_candidates'
                    when jsonb_typeof(p->'buy') = 'array' then p->'buy' else '[]'::jsonb end) with ordinality b(b, o)), '{}');
    -- only as many candidates as there are free places (held less sold, against max_names)
    buys := buys[1:greatest(0, (select c.max_names from kaibot.notify_config c)
                 - ((select count(*) from jsonb_object_keys(case when jsonb_typeof(p->'held') = 'object' then p->'held' else '{}'::jsonb end))::int
                    - cardinality(sells)))];
    buys := coalesce(buys, '{}');
    c_at := kaibot.notify_close_at(d);
    s_at := c_at - interval '10 minutes';
    insert into kaibot.notify_send (strategy, session, decision_event_id, send_at, close_at, sells, buys, held)
      values (rule, d, e.id, s_at, c_at, sells, buys,
              (select count(*) from jsonb_object_keys(case when jsonb_typeof(p->'held') = 'object' then p->'held' else '{}'::jsonb end)))
      on conflict (strategy, session) do update set decision_event_id = excluded.decision_event_id,
        send_at = excluded.send_at, close_at = excluded.close_at, sells = excluded.sells, buys = excluded.buys,
        held = excluded.held;
    if cardinality(sells) + cardinality(buys) = 0 then
      title := 'No orders on ' || kaibot.notify_day(d);
      body := 'kaibo keeps all ' || (select n.held from kaibot.notify_send n where n.strategy = rule and n.session = d)
              || ' stocks this time.';
    else
      title := 'Plan for ' || coalesce(kaibot.notify_when(s_at, tz), kaibot.notify_day(d));
      body := concat_ws(', ',
                case when cardinality(sells) > 0 then 'sell ' || cardinality(sells) || ' (' || kaibot.notify_names(sells) || ')' end,
                case when cardinality(buys) > 0 then 'buy up to ' || cardinality(buys) || ' (' || kaibot.notify_names(buys) || ')' end);
      body := upper(left(body, 1)) || substr(body, 2) || '.';
    end if;
    perform kaibot.notify_emit('plan:' || rule || ':' || d, 'plan', title, body, '/activity', 'plan-' || d, e.id,
                               coalesce(c_at, t) + interval '1 day', t);
    return 'plan';

  elsif e.type = 'multi_day_orders' then
    d := (p->>'session')::date;
    select n.sells into sells from kaibot.notify_send n where n.strategy = rule and n.session = d;
    for x in select * from jsonb_array_elements(case when jsonb_typeof(p->'sent') = 'array' then p->'sent' else '[]'::jsonb end) loop
      continue when x->>'symbol' is null or x->>'side' not in ('buy', 'sell');
      insert into kaibot.notify_order as o (strategy, session, symbol, side, purpose, ordered, coids, state, reason)
        values (rule, d, x->>'symbol', x->>'side', x->>'side', (x->>'qty')::numeric,
                array_remove(array[x->>'coid'], null), x->>'state', x->>'reason')
        on conflict (strategy, session, symbol, side) do update set
          ordered = greatest(o.ordered, excluded.ordered),
          coids = case when excluded.coids[1] is null or excluded.coids[1] = any (o.coids) then o.coids
                       else o.coids || excluded.coids end,
          state = excluded.state, reason = coalesce(excluded.reason, o.reason), held_back = null;
    end loop;
    -- held back before sending ([[symbol, why]]): withheld buys and skipped targets; a sale is never withheld
    for x in select * from jsonb_array_elements(
               (case when jsonb_typeof(p->'withheld') = 'array' then p->'withheld' else '[]'::jsonb end)
               || (case when jsonb_typeof(p->'skipped') = 'array' then p->'skipped' else '[]'::jsonb end)) loop
      continue when jsonb_typeof(x) <> 'array' or x->>0 is null;
      sym := x->>0;
      sd := case when sym = any (coalesce(sells, '{}')) then 'sell' else 'buy' end;
      insert into kaibot.notify_order as o (strategy, session, symbol, side, purpose, held_back)
        values (rule, d, sym, sd, sd, coalesce(nullif(x->>1, ''), 'held back'))
        on conflict (strategy, session, symbol, side) do update set
          held_back = case when o.coids = '{}' then excluded.held_back else o.held_back end;
    end loop;
    return 'orders';

  elsif e.type = 'multi_day_fill' then
    q := (p->>'qty')::numeric;
    if q is null or q <= 0 or p->>'symbol' is null or p->>'side' not in ('buy', 'sell') then
      return 'not a fill';
    end if;
    d := kaibot.notify_session_of(p->>'coid', coalesce((p->>'ts')::timestamptz, e.ts));
    insert into kaibot.notify_order as o (strategy, session, symbol, side, run_id, purpose, coids, filled, value, last_fill_ts)
      values (rule, d, p->>'symbol', p->>'side', e.run_id, coalesce(p->>'purpose', p->>'side'),
              array_remove(array[p->>'coid'], null), q, q * (p->>'px')::numeric,
              coalesce((p->>'ts')::timestamptz, e.ts))
      on conflict (strategy, session, symbol, side) do update set
        filled = o.filled + excluded.filled, value = o.value + excluded.value, run_id = coalesce(o.run_id, excluded.run_id),
        purpose = case when excluded.purpose = 'stop' then 'stop' else coalesce(o.purpose, excluded.purpose) end,
        coids = case when excluded.coids[1] is null or excluded.coids[1] = any (o.coids) then o.coids
                     else o.coids || excluded.coids end,
        last_fill_ts = greatest(o.last_fill_ts, excluded.last_fill_ts);
    return 'fill';

  elsif e.type = 'multi_day_unfilled' then
    if p->>'symbol' is null or p->>'side' not in ('buy', 'sell') then
      return 'not an order';
    end if;
    d := coalesce((p->>'session')::date, kaibot.notify_session_of(p->>'coid', e.ts));
    insert into kaibot.notify_order as o (strategy, session, symbol, side, purpose, ordered, coids, state, unfilled_seen)
      values (rule, d, p->>'symbol', p->>'side', coalesce(p->>'purpose', p->>'side'), (p->>'qty')::numeric,
              array_remove(array[p->>'coid'], null), coalesce(p->>'status', 'expired'), true)
      on conflict (strategy, session, symbol, side) do update set
        ordered = greatest(o.ordered, excluded.ordered), state = excluded.state, unfilled_seen = true;
    return 'unfilled';

  else  -- the critical events: one safety notification each
    select s.title, s.body into title, body from kaibot.notify_safety_text(e.type, p) s;
    perform kaibot.notify_emit('safety:' || e.id, 'safety', title, body, '/safety', 'safety-' || e.id, e.id,
                               t + interval '1 day', t);
    return 'safety';
  end if;
end $$;

-- ---------------------------------------------------------------- an order's final word
create or replace function kaibot.notify_order_text(o kaibot.notify_order, p_tz text, out title text, out body text)
language plpgsql stable security definer set search_path = '' as $$
declare
  avg_px numeric := case when o.filled > 0 then o.value / o.filled end;
  cost numeric;
  pnl numeric;
  missing numeric := greatest(coalesce(o.ordered, o.filled) - o.filled, 0);
  why text;
  verb text := case o.side when 'buy' then 'Bought' else 'Sold' end;
  noun text := case o.side when 'buy' then 'Buy' else 'Sale' end;
  at_ text := case when o.last_fill_ts is not null then kaibot.notify_when(o.last_fill_ts, p_tz) end;
begin
  if o.side = 'sell' and o.filled > 0 then  -- the book's average cost at the last close it held the shares
    select lp.avg_cost into cost from kaibot.ledger_position lp
     where lp.strategy = o.strategy and lp.symbol = o.symbol and lp.session < o.session and lp.qty > 0
       and (o.run_id is null or lp.run_id = o.run_id)
     order by lp.session desc limit 1;
    pnl := case when cost is not null then round((avg_px - cost) * o.filled, 2) end;
  end if;
  why := case
    when o.held_back is not null and o.filled = 0 and o.coids = '{}' then 'held back before sending: ' || o.held_back
    when o.state = 'rejected' then 'the broker refused it' || coalesce(': ' || kaibot.notify_clip(regexp_replace(o.reason, '<[^>]*>', ' ', 'g'), 120), '')
    when o.state in ('expired', 'canceled', 'cancelled') or o.unfilled_seen then 'the order ' || o.state || ' at the close'
    else 'no fill was reported by the close' end;

  if o.purpose = 'stop' then
    title := 'Last-resort stop sold ' || kaibot.notify_qty(o.filled) || ' ' || o.symbol || ' at '
             || kaibot.notify_money(avg_px) || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := concat_ws(' · ', at_, kaibot.notify_money(o.value) || ' in total',
                      case when cost is not null then 'bought at ' || kaibot.notify_money(cost) || ' on average' end);
  elsif o.filled > 0 and missing = 0 then
    title := verb || ' ' || kaibot.notify_qty(o.filled) || ' ' || o.symbol || ' at ' || kaibot.notify_money(avg_px)
             || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := concat_ws(' · ', at_, kaibot.notify_money(o.value) || ' in total',
                      case when cost is not null then 'bought at ' || kaibot.notify_money(cost) || ' on average' end);
  elsif o.filled > 0 then
    title := verb || ' ' || kaibot.notify_qty(o.filled) || ' of ' || kaibot.notify_qty(o.ordered) || ' ' || o.symbol
             || ' at ' || kaibot.notify_money(avg_px) || coalesce(' · ' || kaibot.notify_change(pnl), '');
    body := kaibot.notify_qty(missing) || ' not filled: ' || why || '.'
            || case when o.side = 'sell' then ' The rest is sold at the next session.' else '' end
            || coalesce(' ' || at_, '');
  else
    title := noun || ' of ' || coalesce(kaibot.notify_qty(o.ordered) || ' ', '') || o.symbol || ' not '
             || case when o.held_back is not null and o.coids = '{}' then 'sent' else 'filled' end;
    body := upper(left(why, 1)) || substr(why, 2) || '.'
            || case when o.side = 'sell' then ' kaibo tries again at the next session.' else '' end;
  end if;
end $$;

-- ---------------------------------------------------------------- what time alone makes due
create or replace function kaibot.notify_due(p_now timestamptz default null) returns int
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  tz text := coalesce((select c.tz from kaibot.notify_config c), 'Europe/Berlin');
  n int := 0;
  s record;
  o kaibot.notify_order;
  m record;
  c_at timestamptz;
  mins int;
  today date := (t at time zone 'America/New_York')::date;
  live jsonb;
begin
  -- the reminder: 10 minutes before the send window
  for s in select * from kaibot.notify_send ns
            where ns.send_at is not null and t >= ns.send_at - interval '10 minutes' and t < ns.send_at
              and cardinality(ns.sells) + cardinality(ns.buys) > 0 loop
    mins := greatest(1, ceil(extract(epoch from (s.send_at - t)) / 60)::int);
    if kaibot.notify_emit('reminder:' || s.strategy || ':' || s.session, 'reminder',
         'Orders go out in ' || mins || ' minute' || case when mins = 1 then '' else 's' end || ': '
           || concat_ws(', ', case when cardinality(s.sells) > 0 then kaibot.notify_count(cardinality(s.sells), 'sell', 'sells') end,
                              case when cardinality(s.buys) > 0 then 'up to ' || kaibot.notify_count(cardinality(s.buys), 'buy', 'buys') end),
         'At ' || kaibot.notify_clock(s.send_at, tz) || '. '
           || initcap(left(concat_ws('; ', case when cardinality(s.sells) > 0 then 'sell ' || kaibot.notify_names(s.sells) end,
                              case when cardinality(s.buys) > 0 then 'buy ' || kaibot.notify_names(s.buys) end), 1))
           || substr(concat_ws('; ', case when cardinality(s.sells) > 0 then 'sell ' || kaibot.notify_names(s.sells) end,
                              case when cardinality(s.buys) > 0 then 'buy ' || kaibot.notify_names(s.buys) end), 2) || '.',
         '/activity', 'reminder-' || s.session, s.decision_event_id, s.send_at, t) is not null then
      n := n + 1;
    end if;
  end loop;

  -- each order's final word (and an update when a fill comes after it)
  for o in select * from kaibot.notify_order x
            where x.session >= today - 7 and (x.final_at is null or x.filled > coalesce(x.final_filled, 0))
            order by x.session, x.side desc, x.symbol loop
    c_at := coalesce(kaibot.notify_close_at(o.session),
                     (o.session + time '16:00') at time zone 'America/New_York');
    if o.final_at is null and not (
         (o.purpose = 'stop' and o.last_fill_ts <= t - interval '2 minutes')
      or (o.purpose is distinct from 'stop' and o.ordered > 0 and o.filled >= o.ordered)
      or (o.purpose is distinct from 'stop' and o.ordered is null and o.filled > 0 and o.last_fill_ts <= t - interval '5 minutes')
      or (o.purpose is distinct from 'stop' and (o.unfilled_seen or t >= c_at + interval '20 minutes'))) then
      continue;
    end if;
    select x.title, x.body into m from kaibot.notify_order_text(o, tz) x;
    perform kaibot.notify_emit(
      case when o.final_at is null then 'order:' else 'order-update:' end || o.strategy || ':' || o.session || ':'
        || o.symbol || ':' || o.side || case when o.final_at is null then '' else ':' || o.filled end,
      case when o.purpose = 'stop' then 'safety' else 'order' end,
      case when o.final_at is null then m.title else 'Update: ' || m.title end, m.body,
      case when o.purpose = 'stop' then '/safety' else '/activity' end,
      'order-' || o.session || '-' || o.symbol || '-' || o.side, null, t + interval '1 day', t);
    update kaibot.notify_order x set final_at = coalesce(x.final_at, t), final_filled = x.filled
     where x.strategy = o.strategy and x.session = o.session and x.symbol = o.symbol and x.side = o.side;
    n := n + 1;
  end loop;

  -- the summary of a send: every order final, or the close + 25 minutes
  for s in select x.strategy, x.session, count(*)::int as total,
                  count(*) filter (where x.side = 'sell' and x.filled > 0)::int as sold,
                  count(*) filter (where x.side = 'buy' and x.filled > 0)::int as bought,
                  count(*) filter (where x.filled > 0 and x.filled < coalesce(x.ordered, x.filled))::int as part,
                  count(*) filter (where x.filled = 0)::int as nofill,
                  bool_and(x.final_at is not null) as all_final
             from kaibot.notify_order x
            where x.session >= today - 3 and x.purpose is distinct from 'stop'
            group by x.strategy, x.session loop
    c_at := coalesce(kaibot.notify_close_at(s.session), (s.session + time '16:00') at time zone 'America/New_York');
    continue when not (s.all_final or t >= c_at + interval '25 minutes');
    if kaibot.notify_emit('summary:' || s.strategy || ':' || s.session, 'summary',
         'Orders done: ' || concat_ws(', ',
            case when s.sold > 0 then s.sold || ' sold' end, case when s.bought > 0 then s.bought || ' bought' end,
            case when s.part + s.nofill = 0 then 'all filled' when s.nofill = s.total then 'none filled' end,
            case when s.part > 0 then s.part || ' only in part' end,
            case when s.nofill > 0 and s.nofill < s.total then s.nofill || ' not filled' end),
         kaibot.notify_day(s.session) || '. Activity has each order.', '/activity', 'summary-' || s.session,
         null, t + interval '1 day', t) is not null then
      n := n + 1;
    end if;
  end loop;

  -- the engine silent in market hours (0057's liveness rule), and silent while orders are due
  c_at := kaibot.notify_close_at(today);
  if c_at is not null and t >= (today + time '09:30') at time zone 'America/New_York' and t < c_at then
    begin
      live := kaibot.engine_liveness(t);
    exception when others then
      live := null;
    end;
    if live->>'verdict' in ('stale', 'error', 'missing') then
      if kaibot.notify_emit('silent:' || today, 'safety', 'kaibo is not running',
           'It cannot send orders until it is back.'
             || coalesce(' Last sign of life: ' || kaibot.notify_when((live->>'ts')::timestamptz, tz) || '.', ''),
           '/safety', 'silent-' || today, null, t + interval '1 day', t) is not null then
        n := n + 1;
      end if;
      if exists (select 1 from kaibot.notify_send x where x.session = today and x.send_at <= t
                   and cardinality(x.sells) + cardinality(x.buys) > 0)
         and kaibot.notify_emit('silent-send:' || today, 'safety', 'Orders are due and kaibo is not running',
               'The send window is open now; nothing goes out until kaibo is back.', '/safety', 'silent-send-' || today,
               null, t + interval '1 day', t) is not null then
        n := n + 1;
      end if;
    end if;
  end if;
  return n;
end $$;

-- ---------------------------------------------------------------- the sender's poke (pg_net, asynchronous)
create or replace function kaibot.notify_poke(p_now timestamptz default null) returns bigint
language plpgsql security definer set search_path = '' as $$
declare
  url text := (select c.sender_url from kaibot.notify_config c);
  rid bigint;
begin
  if url is null or url !~ '^https://[^[:space:]]+$' then
    return null;
  end if;
  rid := net.http_post(url := url, body := '{}'::jsonb, headers := '{"Content-Type": "application/json"}'::jsonb,
                       timeout_milliseconds := 30000);
  update kaibot.notify_config set last_poke_at = coalesce(p_now, now());
  return rid;
exception when others then
  return null;  -- a poke that cannot be queued is tried again at the next tick
end $$;

-- ---------------------------------------------------------------- the minute's work (pg_cron)
create or replace function kaibot.notify_tick(p_now timestamptz default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := coalesce(p_now, now());
  r record;
  said text;
  handled int := 0;
  failed int := 0;
  due int := 0;
  poked boolean := false;
begin
  for r in select b.id, b.event_id from kaibot.notify_outbox b where b.done_at is null order by b.id limit 500
           for update skip locked loop
    begin
      said := kaibot.notify_handle(r.event_id, t);
      update kaibot.notify_outbox set done_at = t, error = null where id = r.id;
      handled := handled + 1;
    exception when others then
      get stacked diagnostics said = message_text;
      update kaibot.notify_outbox set done_at = t, error = left(said, 500) where id = r.id;
      raise warning 'kaibot.notify_tick: outbox row % (event %) failed: %', r.id, r.event_id, said;
      failed := failed + 1;
    end;
  end loop;
  begin
    due := kaibot.notify_due(t);
  exception when others then
    get stacked diagnostics said = message_text;
    raise warning 'kaibot.notify_tick: notify_due failed: %', said;
  end;
  -- housekeeping: two weeks of outbox, ninety days of notifications
  delete from kaibot.notify_outbox where done_at < t - interval '14 days';
  delete from kaibot.notify_message where created_at < t - interval '90 days';
  if exists (select 1 from kaibot.notify_delivery dl where dl.status = 'pending' and dl.not_before <= t) then
    poked := kaibot.notify_poke(t) is not null;
  end if;
  return jsonb_build_object('outbox', handled, 'failed', failed, 'due', due, 'poked', poked);
end $$;

-- ---------------------------------------------------------------- the sender's side (service_role only)
create or replace function public.kb_notify_claim(p_limit int default 100) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := now();
  out jsonb;
begin
  update kaibot.notify_config set last_claim_at = t;
  update kaibot.notify_delivery dl set status = 'expired', done_at = t
    from kaibot.notify_message m
   where m.id = dl.message_id and dl.status in ('pending', 'sending') and m.expires_at < t;
  update kaibot.notify_delivery set status = 'pending'
   where status = 'sending' and claimed_at < t - interval '5 minutes' and attempts < 5;
  with picked as (
    select dl.id from kaibot.notify_delivery dl
     where dl.status = 'pending' and dl.not_before <= t and dl.attempts < 5
     order by dl.not_before, dl.id limit greatest(1, least(coalesce(p_limit, 100), 500))
     for update skip locked),
  upd as (
    update kaibot.notify_delivery dl set status = 'sending', attempts = dl.attempts + 1, claimed_at = t
      from picked where dl.id = picked.id returning dl.id, dl.message_id, dl.device_id)
  select coalesce(jsonb_agg(jsonb_build_object(
           'id', u.id, 'channel', d.channel, 'endpoint', d.endpoint, 'p256dh', d.p256dh, 'auth', d.auth,
           'title', m.title, 'body', m.body, 'url', m.url, 'tag', m.tag, 'category', m.category,
           'ttl', greatest(60, least(86400, coalesce(extract(epoch from (m.expires_at - t))::int, 86400))),
           'urgency', case when m.category in ('safety', 'test', 'reminder') then 'high' else 'normal' end)
           order by u.id), '[]'::jsonb) into out
    from upd u join kaibot.notify_message m on m.id = u.message_id join kaibot.notify_device d on d.id = u.device_id;
  return out;
end $$;

-- p_results: [{id, ok, status, error, gone}]: ok -> sent; gone (404/410, Expo DeviceNotRegistered) -> the device is
-- switched off; otherwise tried again after a minute per attempt, at most five times
create or replace function public.kb_notify_report(p_results jsonb) returns int
language plpgsql security definer set search_path = '' as $$
declare
  t timestamptz := now();
  x jsonb;
  n int := 0;
  dev bigint;
begin
  for x in select * from jsonb_array_elements(case when jsonb_typeof(p_results) = 'array' then p_results else '[]'::jsonb end) loop
    select dl.device_id into dev from kaibot.notify_delivery dl where dl.id = (x->>'id')::bigint and dl.status = 'sending';
    continue when dev is null;
    if coalesce((x->>'ok')::boolean, false) then
      update kaibot.notify_delivery set status = 'sent', done_at = t, http_status = (x->>'status')::int, error = null
       where id = (x->>'id')::bigint;
      update kaibot.notify_device set last_ok = t where id = dev;
    elsif coalesce((x->>'gone')::boolean, false) then
      update kaibot.notify_delivery set status = 'gone', done_at = t, http_status = (x->>'status')::int,
             error = left(x->>'error', 300) where id = (x->>'id')::bigint;
      update kaibot.notify_device set active = false, last_error = left(coalesce(x->>'error', 'gone'), 300),
             last_error_at = t, updated_at = t where id = dev;
    else
      update kaibot.notify_delivery dl
         set status = case when dl.attempts >= 5 then 'failed' else 'pending' end,
             not_before = t + make_interval(mins => dl.attempts), done_at = case when dl.attempts >= 5 then t end,
             http_status = (x->>'status')::int, error = left(x->>'error', 300)
       where dl.id = (x->>'id')::bigint;
      update kaibot.notify_device set last_error = left(coalesce(x->>'error', 'failed'), 300), last_error_at = t
       where id = dev;
    end if;
    n := n + 1;
  end loop;
  return n;
end $$;

-- the VAPID public key the sender signs with (its Edge Function secret VAPID_PUBLIC_KEY): written on every run, so
-- the app can tell when its own key (VITE_VAPID_PUBLIC_KEY in Vercel) is a different one. The private key never
-- reaches the database: it is only an Edge Function secret (VAPID_PRIVATE_KEY).
create or replace function public.kb_notify_sender_key(p_public text) returns void
language plpgsql security definer set search_path = '' as $$
begin
  if p_public is null or p_public !~ '^[A-Za-z0-9_-]{86,88}$' then
    raise exception 'not a VAPID public key' using errcode = '22023';
  end if;
  update kaibot.notify_config set vapid_public = p_public where vapid_public is distinct from p_public;
end $$;

-- ---------------------------------------------------------------- the app's side (owner only)
create or replace function public.kb_notify_status(p_endpoint text default null) returns jsonb
language plpgsql stable security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  return jsonb_build_object(
    'vapid_public', (select c.vapid_public from kaibot.notify_config c),
    'dry_run', (select c.dry_run from kaibot.notify_config c),
    'sender_seen', (select c.last_claim_at from kaibot.notify_config c),
    'devices', coalesce((select jsonb_agg(jsonb_build_object(
        'endpoint', d.endpoint, 'channel', d.channel, 'device', d.device, 'categories', to_jsonb(d.categories),
        'quiet_from', to_char(d.quiet_from, 'HH24:MI'), 'quiet_until', to_char(d.quiet_until, 'HH24:MI'), 'tz', d.tz,
        'active', d.active, 'created_at', d.created_at, 'last_ok', d.last_ok, 'last_error', d.last_error,
        'last_error_at', d.last_error_at) order by d.created_at)
      from kaibot.notify_device d where d.user_id = (select auth.uid())), '[]'::jsonb),
    'recent', coalesce((select jsonb_agg(r.obj order by r.created_at desc) from (
        select m.created_at, jsonb_build_object('title', m.title, 'body', m.body, 'category', m.category,
               'created_at', m.created_at, 'dry_run', m.dry_run, 'status', dl.status, 'url', m.url) as obj
          from kaibot.notify_message m join kaibot.notify_delivery dl on dl.message_id = m.id
          join kaibot.notify_device d on d.id = dl.device_id
         where d.user_id = (select auth.uid()) and (p_endpoint is null or d.endpoint = p_endpoint)
         order by m.created_at desc limit 20) r), '[]'::jsonb));
end $$;

create or replace function public.kb_notify_subscribe(p_channel text, p_endpoint text, p_p256dh text, p_auth text,
                                                      p_device text, p_categories text[], p_quiet_from text,
                                                      p_quiet_until text, p_tz text) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  uid uuid := (select auth.uid());
  tz text := coalesce(nullif(btrim(p_tz), ''), 'Europe/Berlin');
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  perform now() at time zone tz;  -- an unknown time zone fails here, with Postgres' own message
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
      updated_at = now();
  return jsonb_build_object('ok', true);
end $$;

create or replace function public.kb_notify_unsubscribe(p_endpoint text) returns jsonb
language plpgsql security definer set search_path = '' as $$
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  delete from kaibot.notify_device d where d.endpoint = p_endpoint and d.user_id = (select auth.uid());
  return jsonb_build_object('ok', found);
end $$;

-- one test notification to this device (or every device of the owner), sent at once, also in a dry run
create or replace function public.kb_notify_test(p_endpoint text default null) returns jsonb
language plpgsql security definer set search_path = '' as $$
declare
  dev bigint;
  mid bigint;
  n int := 0;
begin
  if not kaibot.is_owner() then raise exception 'not authorised' using errcode = '42501'; end if;
  if exists (select 1 from kaibot.notify_message m where m.category = 'test' and m.created_at > now() - interval '15 seconds') then
    raise exception 'one test every 15 seconds' using errcode = '22023';
  end if;
  for dev in select d.id from kaibot.notify_device d where d.user_id = (select auth.uid()) and d.active
               and (p_endpoint is null or d.endpoint = p_endpoint) loop
    mid := kaibot.notify_emit('test:' || gen_random_uuid(), 'test', 'Test from kaibo',
             'Notifications reach this device. Tap to open Settings.', '/settings', 'test', null,
             now() + interval '1 hour', now(), dev);
    n := n + 1;
  end loop;
  if n > 0 then
    perform kaibot.notify_poke();
  end if;
  return jsonb_build_object('ok', n > 0, 'devices', n);
end $$;

-- ---------------------------------------------------------------- rights
do $$
declare f text;
begin
  foreach f in array array['kaibot.notify_money(numeric)', 'kaibot.notify_change(numeric)', 'kaibot.notify_qty(numeric)',
      'kaibot.notify_day(date)', 'kaibot.notify_when(timestamptz, text)', 'kaibot.notify_clock(timestamptz, text)',
      'kaibot.notify_names(text[], int)', 'kaibot.notify_count(int, text, text)', 'kaibot.notify_close_at(date)',
      'kaibot.notify_clip(text, int)', 'kaibot.notify_session_of(text, timestamptz)',
      'kaibot.notify_safety_text(text, jsonb)', 'kaibot.notify_handle(bigint, timestamptz)',
      'kaibot.notify_order_text(kaibot.notify_order, text)', 'kaibot.notify_due(timestamptz)',
      'kaibot.notify_poke(timestamptz)', 'kaibot.notify_tick(timestamptz)',
      'kaibot.notify_emit(text, text, text, text, text, text, bigint, timestamptz, timestamptz, bigint)'] loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
  end loop;
  foreach f in array array['public.kb_notify_claim(int)', 'public.kb_notify_report(jsonb)', 'public.kb_notify_sender_key(text)'] loop
    execute format('revoke all on function %s from public, anon, authenticated', f);
    execute format('grant execute on function %s to service_role', f);
  end loop;
  foreach f in array array['public.kb_notify_status(text)',
      'public.kb_notify_subscribe(text, text, text, text, text, text[], text, text, text)',
      'public.kb_notify_unsubscribe(text)', 'public.kb_notify_test(text)'] loop
    execute format('revoke all on function %s from public, anon', f);
    execute format('grant execute on function %s to authenticated', f);
  end loop;
end $$;

-- ---------------------------------------------------------------- the minute job
select cron.schedule('kaibot_notify_tick', '* * * * *', 'select kaibot.notify_tick()');
