-- 0102: the push-notification path gets an alarm of its own on the dead-man's check (audit 6 B6-7, #1588).
-- After 0065 (it replaces 0065's kaibot.deadman_watch) and 0093 (it replaces 0093's kaibot.deadman_tick).
--
-- Status (applied or pending): docs/ops/migrations_pending.md.
-- Production migrations are the stakeholder's: Product applies this one (it replaces both dead-man ticks).
-- Apply outside 09:30-16:00 ET.
--
-- Why. kaibot.notify_tick (0074) marks an outbox row done when kaibot.notify_handle raises for its event and only
-- raises a WARNING: that notification is lost, and the error text sits in kaibot.notify_outbox.error, which nothing
-- read. When the sender (Edge Function notify-send) is down or its secrets are missing, deliveries wait and later
-- expire, also unseen. So a safety push (a halt) could be lost and nothing said so.
--
-- The change (no table change; no new pg_cron job; the dead-man's acting code is not changed by a byte):
--   1. kaibot.notify_path_state(now): counts kaibot.notify_outbox rows with an error done in the last 24 hours and
--      kaibot.notify_delivery rows still 'pending' whose not_before is more than 15 minutes ago (a delivery held for
--      quiet hours has a later not_before and does not count). `bad` when either count is above 0. Its message
--      names the counts only, never a payload or an error text. Any read error is `bad` too (fails closed: "the
--      notification check could not be read"). Never raises.
--   2. kaibot.deadman_watch (the alert-only tick, outside 13:00-21:59 UTC on weekdays): 0065's, with /fail while the
--      path is bad (after the database-size alarm, before the success ping).
--   3. kaibot.deadman_tick (the acting tick, 13:00-21:59 UTC on weekdays): 0093's, with /fail while the path is bad
--      where it would otherwise ping success (every other alarm keeps its place first). So it rings at any hour.
-- The alarm clears by itself: when the sender has drained the deliveries, and 24 hours after the last outbox error.
-- The caller secret of notify-send (the other half of B6-7) is #1587's A6-12 (migration 0095, PR #1770).
--
-- Guard. One transaction; it refuses (raises, nothing changed) unless kaibot.deadman_watch is 0065's (or this file's)
-- and kaibot.deadman_tick is 0093's (or this file's).
-- Additive: one new function, `create or replace` of the two ticks. No drop, delete or truncate.
-- Changes no trading behaviour.
--
-- Check after applying (read-only, except the ticks, which pg_cron runs anyway):
--   select kaibot.notify_path_state(now());          -- {"bad": false, "errors": 0, "stale": 0, ...} when all is well
--   select prosrc like '%notify_path_state%' from pg_proc where oid = 'kaibot.deadman_watch(timestamptz)'::regprocedure;  -- true
--   select prosrc like '%notify_path_state%' from pg_proc where oid = 'kaibot.deadman_tick(timestamptz)'::regprocedure;   -- true
--   select has_function_privilege('service_role', 'kaibot.notify_path_state(timestamptz)', 'execute');                     -- false

begin;

-- #1519 (audit 6 B6-3): refuses to run over a database that already has a later migration, so re-running this
-- file can never put back older function bodies (docs/ops/migrations_pending.md, "Never").
do $kb_level$
declare lvl integer;
begin
  if to_regprocedure('public.kb_schema_level()') is not null then
    execute 'select public.kb_schema_level()' into lvl;
    if lvl > 102 then
      raise exception '0102 is older than this database (schema level %): an applied migration is never run again (#1519)', lvl;
    end if;
  end if;
end
$kb_level$;

do $guard$
declare
  w text;
  t text;
begin
  select prosrc into w from pg_proc where oid = to_regprocedure('kaibot.deadman_watch(timestamptz)');
  if w is null or w not like '%kaibot.db_size()%' then
    raise exception '0102: kaibot.deadman_watch is not 0065''s (or 0102''s): apply 0065 first; nothing changed';
  end if;
  select prosrc into t from pg_proc where oid = to_regprocedure('kaibot.deadman_tick(timestamptz)');
  if t is null or t not like '%deadman_key_probe_step%' then
    raise exception '0102: kaibot.deadman_tick is not 0093''s (or 0102''s): apply 0093 first; nothing changed';
  end if;
end
$guard$;

-- the push-notification path's verdict (point 1 above); never raises
create or replace function kaibot.notify_path_state(p_now timestamptz default null)
returns jsonb
language plpgsql
stable
security definer
set search_path = kaibot, pg_temp
as $$
declare
  t timestamptz := coalesce(p_now, now());
  errs int;
  stale int;
  parts text[] := '{}';
begin
  select count(*) into errs from kaibot.notify_outbox
   where error is not null and done_at > t - interval '24 hours' and done_at <= t;
  select count(*) into stale from kaibot.notify_delivery
   where status = 'pending' and not_before < t - interval '15 minutes';
  if errs > 0 then
    parts := parts || format('%s notification %s failed in the last 24 h and %s not sent (kaibot.notify_outbox.error)',
                             errs, case when errs = 1 then 'event' else 'events' end,
                             case when errs = 1 then 'was' else 'were' end);
  end if;
  if stale > 0 then
    parts := parts || format('%s notification %s pending for more than 15 min (is notify-send running? '
                             'docs/ops/notifications.md)', stale,
                             case when stale = 1 then 'delivery' else 'deliveries' end);
  end if;
  return jsonb_build_object('bad', errs > 0 or stale > 0, 'errors', errs, 'stale', stale,
                            'msg', 'kaibot notifications: ' || coalesce(array_to_string(parts, '; '), ''));
exception when others then
  return jsonb_build_object('bad', true, 'errors', null, 'stale', null,
                            'msg', 'kaibot notifications: the notification check could not be read (SQLSTATE '
                                   || sqlstate || ')');
end;
$$;

-- 0065's alert-only tick, with the notification path (point 2 above)
create or replace function kaibot.deadman_watch(p_now timestamptz default null)
returns text
language plpgsql
security definer
set search_path = kaibot, pg_temp
as $$
declare
  t timestamptz := coalesce(p_now, now());
  utc timestamp := t at time zone 'UTC';
  st text;
  fresh boolean;
  l jsonb;
  sz jsonb := null;  -- 0065: the database size, read only where this tick pings
  np jsonb := null;  -- 0102: the push-notification path (kaibot.notify_path_state)
begin
  begin  -- the error mark: since when the fresh heartbeat says `error`; never stops the tick
    select coalesce(h.detail->>'state', ''), h.ts > t - interval '180 seconds' into st, fresh
      from kaibot.heartbeat h where h.process = 'engine';
    if coalesce(fresh, false) and st = 'error' then
      insert into kaibot.deadman_mark (name, last_id, since) values ('engine_error', 0, t)
        on conflict (name) do update set since = coalesce(kaibot.deadman_mark.since, excluded.since);
    else
      insert into kaibot.deadman_mark (name, last_id, since) values ('engine_error', 0, null)
        on conflict (name) do update set since = null;
    end if;
  exception when others then
    null;
  end;
  if extract(isodow from utc) between 1 and 5 and extract(hour from utc) between 13 and 21 then
    return 'the acting tick pings this minute';
  end if;
  l := kaibot.engine_liveness(t);
  begin  -- 0065: a failure of this read never stops the tick (the ping is then 0057's)
    sz := kaibot.db_size();
  exception when others then
    sz := null;
  end;
  np := kaibot.notify_path_state(t);  -- 0102: never raises (a read error is itself bad)
  if (sz->>'over')::boolean is true then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (alert-only tick): ' || (sz->>'msg') || '; ' || (l->>'msg'));
  elsif (np->>'bad')::boolean is true then
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (alert-only tick): ' || (np->>'msg') || '; ' || (l->>'msg'));
  elsif l->>'verdict' in ('alive', 'planned_stop') then
    perform kaibot.deadman_ping('success', 'kaibot dead-man (alert-only tick): ' || (l->>'msg'));
  else
    perform kaibot.deadman_ping('fail', 'kaibot dead-man (alert-only tick): ' || (l->>'msg'));
  end if;
  return (l->>'verdict') || case when (sz->>'over')::boolean is true then '; database size' else '' end
                         || case when (np->>'bad')::boolean is true then '; notifications' else '' end;
exception when others then
  perform kaibot.deadman_ping('fail', 'kaibot dead-man alert-only tick FAILED: ' || sqlerrm);
  return 'failed: ' || sqlerrm;
end;
$$;

-- 0093's acting tick, with the notification path (point 3 above)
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

revoke all on function kaibot.notify_path_state(timestamptz) from public, anon, authenticated, service_role;
revoke all on function kaibot.deadman_watch(timestamptz) from public, anon, authenticated;
revoke all on function kaibot.deadman_tick(timestamptz) from public, anon, authenticated;

commit;
