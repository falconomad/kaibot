-- 0109: the last-resort stop (the off-box dead-man) and the backup guard follow the main run's own switches
-- (M38 B4 part 2 #1908, decision 31 G5).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- After 0107 and 0103 (refused without 0103), after 0094 and after 0102 (refused without it). **Outside 09:30-16:00 ET** (it changes the dead-man);
-- Product applies it. Merge with #1908 part 2's code (the backup guard's half, engine/watchdog.py).
--
-- What it changes.
-- 1) New `kaibot.main_run_net_off(key, now)`: true only for the newest running or paused paper run whose profile is
--    Custom, whose version in force at that day's 09:30 New York has the net off, and whose session the engine did not
--    refuse. Any error, and any missing, null or wrongly typed part of the
--    answer, is false: the net stays on. The same rule as engine/run_profile.main_run_net_off.
-- 2) `kaibot.deadman_check` is 0080's body with one block (marked 0109): with `net_deadman` off and the engine silent
--    it reads nothing, cancels nothing, sells nothing and answers 'net off'. `force` (a drill by hand) still acts.
-- 3) `kaibot.deadman_tick` is 0102's body (0093's plus the push-notification alarm) with one branch (marked 0109): 'net off' is a /fail ping that says the
--    engine is silent and nothing was done.
-- 4) `run_profile_field.live = true` for `net_watchdog` and `net_deadman`. `net_failsafe_stops` stays not live: both
--    of Custom's rules are pre-registered without stops, so there is nothing to switch off.
-- A run without a profile, or with any other kind, or with the net on: the dead-man is exactly as before.
-- deadman_act, deadman_flatten and pg_cron's job are unchanged. No table change; no delete, drop or truncate.
--
-- Guard: refuses (nothing changed) unless deadman_check is 0080's and deadman_tick is 0102's, or both are this file's.
--
-- Check after applying (read-only):
--   select kaibot.main_run_net_off('net_deadman', now());                          -- false (no such run today)
--   select count(*) from pg_proc where pronamespace = 'kaibot'::regnamespace
--     and proname in ('deadman_check', 'deadman_tick') and prosrc like '%net off%';                       -- 2
--   select prosrc like '%notify_path_state%' from pg_proc where oid = 'kaibot.deadman_tick(timestamptz)'::regprocedure;  -- true
--   select has_function_privilege('authenticated', 'kaibot.main_run_net_off(text, timestamptz)', 'execute');  -- false
--   select count(*) from cron.job where jobname = 'kaibot_deadman';                                       -- 1

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 109 then
      raise exception '0109 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $guard$
declare
  c text;
  k text;
begin
  if to_regclass('kaibot.run_profile_field') is null then
    raise exception '0109 needs 0103 (kaibot.run_profile_field): apply 0103 first';
  end if;
  select prosrc into c from pg_proc where oid = to_regprocedure('kaibot.deadman_check(boolean, boolean, timestamptz)');
  select prosrc into k from pg_proc where oid = to_regprocedure('kaibot.deadman_tick(timestamptz)');
  if c is null or c not like '%req_splits%' or k is null or k not like '%deadman_key_probe_step%'
     or k not like '%notify_path_state%'  -- 0102's push-notification alarm (audit 8 O8-1)
     or (c like '%net off%') <> (k like '%net off%') then
    raise exception '0109: deadman_check is not 0080''s or deadman_tick is not 0102''s: nothing changed';
  end if;
end
$guard$;

create or replace function kaibot.main_run_net_off(p_key text, p_now timestamptz) returns boolean
language plpgsql stable security definer set search_path = '' as $$
declare
  rid bigint;
  prof jsonb;
  last jsonb;
begin
  select r.id into rid from kaibot.run r where r.status in ('running', 'paused') and coalesce(r.kind, 'paper') = 'paper'
    order by r.id desc limit 1;
  if rid is null then return false; end if;
  prof := public.kb_engine_run_profile(rid,
            ((p_now at time zone 'America/New_York')::date + time '09:30') at time zone 'America/New_York');
  -- null-proof (QA-Ops on #1961): an answer without kind, version or nets_off is one nobody could read: the net is on
  if prof is null or coalesce(prof->>'kind', '') <> 'custom' or jsonb_typeof(prof->'nets_off') is distinct from 'array'
     or jsonb_typeof(prof->'version') is distinct from 'number' or not coalesce((prof->'nets_off') ? p_key, false) then
    return false;
  end if;
  if not exists (select 1 from kaibot.run r join kaibot.run_profile p on p.id = r.profile_id
                  where r.id = rid and p.archived_at is null) then
    return false;  -- the profile is gone
  end if;
  -- a version whose session the engine refused runs with every net on; so does a refusal that names no version, and
  -- a session record nobody can read
  select e.payload into last from kaibot.event e where e.run_id = rid and e.type = 'session_start'
    order by e.id desc limit 1;
  if last is not null and jsonb_typeof(last) is distinct from 'object' then return false; end if;
  if coalesce(last ? 'profile_refused', false) and last->'profile_refused' is distinct from 'false'::jsonb
     and (jsonb_typeof(last->'profile'->'version') is distinct from 'number'
          or last->'profile'->'version' = prof->'version') then
    return false;
  end if;
  return ((prof->'nets_off') ? p_key) is true;
exception when others then
  return false;  -- fail safe: a switch nobody can read leaves the net on
end $$;
revoke all on function kaibot.main_run_net_off(text, timestamptz) from public, anon, authenticated, service_role;

-- 0080's deadman_check, with 0109's one block
create or replace function kaibot.deadman_check(force boolean default false, p_flatten boolean default null,
                                                p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  base constant text := 'https://paper-api.alpaca.markets';
  t timestamptz := coalesce(p_now, now());
  ny timestamp := t at time zone 'America/New_York';
  ex kaibot.market_calendar_exception%rowtype;
  close_ts timestamp;
  win boolean;
  hb timestamptz;
  key_id text;
  secret text;
  hdr jsonb;
  p kaibot.deadman_pass%rowtype;
  res jsonb;
  said text := null;
begin
  select * into ex from kaibot.market_calendar_exception where day = ny::date;
  close_ts := ny::date + coalesce(ex.close_et, time '16:00');
  if not force then
    if extract(isodow from ny) not between 1 and 5 then
      return 'weekend';
    end if;
    if ex.day is not null and ex.close_et is null then
      return 'market holiday';
    end if;
    if ny < ny::date + time '09:30' or ny >= close_ts then
      return 'market closed';
    end if;
  end if;
  -- the flatten window: from the close minus 4 minutes (watchdog.DEADMAN_BEFORE_CLOSE) to the close
  win := coalesce(p_flatten, ny >= close_ts - interval '4 minutes' and ny < close_ts);
  select h.ts into hb from kaibot.heartbeat h where h.process = 'engine';
  if hb is not null and hb > t - interval '3 minutes' then
    -- a read made while the engine was briefly stale is never acted on later (review of #180)
    update kaibot.deadman_pass set state = 'expired', result = '{"error": "the engine beat again"}'::jsonb
      where state = 'reading';
    return 'engine alive';
  end if;
  -- 0109 (#1908): the main run's Custom profile (paper) has the last-resort stop off: nothing is read from the broker
  -- and nothing is sent. A pass already read is dropped. `force` (a drill by hand) still acts
  if not force and kaibot.main_run_net_off('net_deadman', t) then
    update kaibot.deadman_pass set state = 'expired', result = '{"error": "the last-resort stop is off"}'::jsonb
      where state = 'reading';
    return 'net off';
  end if;
  select decrypted_secret into key_id from vault.decrypted_secrets where name = 'kaibot_alpaca_paper_key_id';
  select decrypted_secret into secret from vault.decrypted_secrets where name = 'kaibot_alpaca_paper_secret';
  if key_id is null or secret is null then
    if not exists (select 1 from kaibot.halt h where h.kind = 'deadman' and h.session = ny::date
                   and h.reason like '%no paper keys%') then
      insert into kaibot.halt (kind, reason, session)
      values ('deadman', 'engine heartbeat stale but no paper keys in Vault: nothing checked', ny::date);
    end if;
    return 'no keys';
  end if;
  hdr := jsonb_build_object('APCA-API-KEY-ID', key_id, 'APCA-API-SECRET-KEY', secret);

  -- act on the newest pass whose answers are in
  -- only a read of the last 3 minutes is acted on; anything older expires (an old view of the account could put a
  -- stop on a position that is flat by now, or sell shares that are gone)
  update kaibot.deadman_pass set state = 'expired', result = '{"error": "read more than 3 minutes ago"}'::jsonb
    where state = 'reading' and (ts < t - interval '3 minutes' or ts > t);
  select * into p from kaibot.deadman_pass dp where dp.state = 'reading' order by dp.id desc limit 1;
  if p.id is not null then
    if exists (select 1 from net._http_response r where r.id = p.req_positions)
       and exists (select 1 from net._http_response r where r.id = p.req_orders)
       -- #1450: and the SPLIT activities read (a pass made before 0080 has none)
       and (p.req_splits is null or exists (select 1 from net._http_response r where r.id = p.req_splits)) then
      res := kaibot.deadman_act(p.id, hdr, win, t);
      if res is not null and not exists (select 1 from kaibot.halt h where h.kind = 'deadman'
                                         and h.session = ny::date and h.reason like 'engine silent%') then
        insert into kaibot.halt (kind, reason, session)
        values ('deadman', format('engine silent (heartbeat %s): entry orders canceled, protective stops checked, '
                                  'multi-day positions kept (pass %s)',
                                  coalesce(to_char(hb, 'YYYY-MM-DD HH24:MI:SS TZ'), 'missing'), p.id), ny::date);
      end if;
      said := coalesce(format('acted: %s entries canceled, %s stops, %s closed, %s sold',
                              jsonb_array_length(res->'canceled'), jsonb_array_length(res->'stops'),
                              jsonb_array_length(res->'closed'), jsonb_array_length(res->'sold')),
                       'pass expired: the broker did not answer');
    else
      return 'waiting for the broker''s answers';
    end if;
  end if;

  -- read the account again: every minute in the flatten window, else every 5 minutes
  if win or force or not exists (select 1 from kaibot.deadman_pass dp where dp.ts > t - interval '5 minutes'
                                 and dp.ts <= t) then
    insert into kaibot.deadman_pass (ts, session, req_positions, req_orders, req_splits)
    values (t, ny::date,
            net.http_get(url := base || '/v2/positions', headers := hdr, timeout_milliseconds := 10000),
            net.http_get(url := base || '/v2/orders', params := '{"status": "open", "nested": "true", "limit": "500"}'::jsonb,
                         headers := hdr, timeout_milliseconds := 10000),
            -- #1450: the venue's SPLIT rows of the last 10 days (failsafe.SPLIT_HOLD_DAYS), read with every pass so
            -- the first pass that acts in the flatten window has them (the watchdog reads them at its flatten)
            net.http_get(url := base || '/v2/account/activities',
                         params := jsonb_build_object('activity_types', 'SPLIT', 'direction', 'desc', 'page_size', '100',
                                                      'after', to_char((t - interval '10 days') at time zone 'UTC',
                                                                       'YYYY-MM-DD"T"HH24:MI:SS"Z"')),
                         headers := hdr, timeout_milliseconds := 10000));
    return coalesce(said || '; ', '') || 'reading the account';
  end if;
  return coalesce(said, 'nothing due');
end;
$$;

-- 0102's deadman_tick, with 0109's one branch
create or replace function kaibot.deadman_tick(p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  before_id bigint;
  said text;
  err text;
  h record;
  halts text := null;
  keys int;
  unreg text := null;  -- 0055: unregistered event names written since the last alert
  mark bigint;
  top bigint;
  live jsonb := null;  -- 0057: the liveness rule, read only where 0055 pinged success
  wd jsonb := null;    -- 0064: the watchdog's heartbeat, read only while the engine is alive in a session
  kp jsonb := null;    -- 0093: the paper keys' verdict (kaibot.deadman_key_state)
  np jsonb := null;    -- 0102: the push-notification path (kaibot.notify_path_state)
  reading bigint;      -- 0093: the pass deadman_check would act on this minute
  unanswered boolean := false;  -- 0093: that pass expired because the broker did not answer
  ny date := (coalesce(p_now, now()) at time zone 'America/New_York')::date;
begin
  begin  -- 0055: never stops the dead-man; skipped for this minute on any error
    select last_id into mark from kaibot.deadman_mark where name = 'unregistered_event' for update;
    select max(e.id), string_agg(distinct coalesce(e.payload->>'name', '?'), ', ') into top, unreg
      from kaibot.event e where e.type = 'unregistered_event' and e.id > coalesce(mark, 0);
    if top is not null then
      insert into kaibot.deadman_mark (name, last_id) values ('unregistered_event', top)
        on conflict (name) do update set last_id = excluded.last_id;
      unreg := 'kaibot: the engine wrote an event its registry does not know: ' || left(unreg, 500)
               || ' (unregistered_event; add it to src/kaibot/engine/event_names.py)';
    else
      unreg := null;
    end if;
  exception when others then
    unreg := null;
  end;
  select coalesce(max(id), 0) into before_id from kaibot.halt where kind = 'deadman';
  begin  -- 0093
    select id into reading from kaibot.deadman_pass where state = 'reading' order by id desc limit 1;
  exception when others then
    reading := null;
  end;
  begin
    said := kaibot.deadman_check(false, null, p_now);
  exception when others then
    get stacked diagnostics err = message_text;
    perform kaibot.deadman_ping('fail', format('kaibot dead-man FAILED: kaibot.deadman_check raised "%s"; it did '
                                               'nothing this minute (docs/ops/failsafe.md)', err)
                                        || coalesce('; ' || unreg, ''));
    return 'failed: ' || err;
  end;
  begin  -- 0093: deadman_act found no 200 answer. deadman_check then says "acted:  entries canceled,  stops, ..."
         -- with blank counts (format() of null is '', so its 'pass expired' fallback never shows): say what happened
    if reading is not null and exists (select 1 from kaibot.deadman_pass dp where dp.id = reading
                                       and dp.state = 'expired'
                                       and dp.result->>'error' = 'the broker did not answer') then
      unanswered := true;
      said := regexp_replace(said, '^acted:  entries canceled,  stops,  closed,  sold',
                             'pass expired: the broker did not answer');
    end if;
  exception when others then
    null;
  end;
  begin  -- 0093: the key probe never stops the dead-man; skipped for this minute on any error
    kp := kaibot.deadman_key_probe_step(p_now);
  exception when others then
    kp := null;
  end;
  begin  -- 0093: a pass that expired unanswered is said once per session (deadman_check writes no row for it)
    if unanswered and not exists (select 1 from kaibot.halt x where x.kind = 'deadman'
                                                  and x.session = ny and x.reason like 'engine silent but the%') then
      insert into kaibot.halt (ts, kind, reason, session)
      values (coalesce(p_now, now()), 'deadman', 'engine silent but the dead-man could not act: the broker did not '
              'answer its account reads (refused keys or the broker down); nothing was cancelled, checked or sold',
              ny);
    end if;
  exception when others then
    null;
  end;
  for h in select reason from kaibot.halt where kind = 'deadman' and id > before_id order by id loop
    halts := coalesce(halts || '; ', '') || h.reason;
  end loop;
  select count(*) into keys from vault.decrypted_secrets
   where name in ('kaibot_alpaca_paper_key_id', 'kaibot_alpaca_paper_secret')
     and coalesce(btrim(decrypted_secret), '') <> '';
  if said in ('engine alive', 'market closed', 'weekend', 'market holiday') then
    begin  -- 0057: a failure of this read never stops the dead-man (the ping is then 0055's)
      live := kaibot.engine_liveness(p_now);
    exception when others then
      live := null;
    end;
  end if;
  if said = 'engine alive' and live->>'verdict' = 'alive' then
    begin  -- 0064: a failure of this read never stops the dead-man (the ping is then 0057's)
      wd := kaibot.watchdog_liveness(p_now);
    exception when others then
      wd := null;
    end;
  end if;
  np := kaibot.notify_path_state(p_now);  -- 0102: never raises (a read error is itself bad)
  if halts is not null then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man halt: ' || halts || coalesce('; ' || unreg, ''));
  elsif keys < 2 then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man: no Alpaca paper keys in Vault (kaibot_alpaca_paper_key_id, '
                                        'kaibot_alpaca_paper_secret): it cannot act if the engine goes silent'
                                        || coalesce('; ' || unreg, ''));
  elsif kp->>'verdict' in ('refused', 'unproven') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man cannot act: ' || (kp->>'msg') || ' (' || said || ')'
                                        || coalesce('; ' || unreg, ''));  -- 0093
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') and unreg is not null then
    perform kaibot.deadman_ping('fail', unreg);  -- 0055: one alert; the next run's success ping clears it
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday')
        and live->>'verdict' in ('stale', 'error', 'missing') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (' || said || '): ' || (live->>'msg'));  -- 0057
  elsif wd->>'verdict' in ('stale', 'missing') then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (engine alive): ' || (wd->>'msg'));  -- 0064
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') and (np->>'bad')::boolean is true then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (' || said || '): ' || (np->>'msg'));  -- 0102
  elsif said in ('engine alive', 'market closed', 'weekend', 'market holiday') then
    perform kaibot.deadman_ping('success', 'kaibot dead-man: ' || said);
  elsif said = 'net off' then  -- 0109: the owner still hears that the engine is silent
    perform kaibot.deadman_ping('fail', 'kaibot: the engine heartbeat is stale and nothing was done about it: the '
                                        'run''s Custom profile has the last-resort stop switched off'
                                        || coalesce('; ' || unreg, ''));
  elsif unanswered then  -- 0093: not "acting": it could not act
    perform kaibot.deadman_ping('fail', 'kaibot dead-man CANNOT ACT, the engine heartbeat is stale and the broker did '
                                        'not answer: ' || said || coalesce('; ' || unreg, ''));
  else
    perform kaibot.deadman_ping('fail', 'kaibot dead-man acting, the engine heartbeat is stale: ' || said
                                        || coalesce('; ' || unreg, ''));
  end if;
  return said || case when keys < 2 and said <> 'no keys' then '; no paper keys in Vault' else '' end
              || case when live->>'verdict' in ('stale', 'error', 'missing') then '; ' || (live->>'verdict')
                      else '' end
              || case when wd->>'verdict' in ('stale', 'missing') then '; watchdog ' || (wd->>'verdict')
                      else '' end
              || case when kp->>'verdict' in ('refused', 'unproven') then '; keys ' || (kp->>'verdict')
                      else '' end
              || case when (np->>'bad')::boolean is true then '; notifications' else '' end;
end;
$$;

update kaibot.run_profile_field set live = true where key in ('net_watchdog', 'net_deadman') and not live;

commit;
